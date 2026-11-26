import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from app.db.bootstrap import prepare_database
from app.db.sessions import create_session
from app.journal.metrics import CostSummary
from app.journal.recorder import JournalRecorder
from app.journal.report import format_report, hosting_line, parse_groups
from tests.agent_fixtures import CAR, LIMITS

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "cost_report.py"


def test_groups_parsed_with_any_id_spelling():
    assert parse_groups(["С1=DS-000001, ds-4", "С2=DS-000002"]) == {"С1": [1, 4], "С2": [2]}


@pytest.mark.parametrize("spec", ["С1", "=DS-000001", "С1=garbage", "С1=S-0005"])
def test_bad_group_spec_is_rejected(spec):
    with pytest.raises(ValueError):
        parse_groups([spec])


def test_hosting_line_divides_machine_price_by_diagnostics():
    limits = LIMITS.model_copy(
        update={"monthly_machine_usd": Decimal(30), "expected_diagnostics_per_month": 600}
    )

    line = hosting_line(limits)

    assert "$30.00 в месяц на 600 диагностик" in line
    assert "$0.0500 на диагностику" in line


def test_report_has_table_and_hosting_line():
    summary = CostSummary(2, 3, Decimal("0.06"), Decimal("0.04"), 0.25)

    report = format_report({"С1": summary}, LIMITS)

    assert "Цена сессии" in report
    assert "С1" in report and "$0.0600" in report and "$0.0400" in report and "25%" in report
    assert "Хостинг и эмбеддинги на CPU" in report


def test_script_prints_the_report_for_a_database(tmp_path):
    url = f"sqlite:///{tmp_path / 'report.db'}"
    engine, factory = prepare_database(url, Decimal("1"))
    with factory() as db:
        session = create_session(db, CAR)
        public_id, number = session.public_id, session.id
    recorder = JournalRecorder(factory, number, [], LIMITS)
    recorder.record(
        "step", {"outcome": "answer", "tokens": {"input": 100, "cached": 50}}, Decimal("0.02")
    )
    engine.dispose()

    result = subprocess.run(
        [sys.executable, str(SCRIPT), f"С1={public_id}", "--database-url", url],
        capture_output=True,
        text=True,
        cwd=SCRIPT.parent.parent,
    )

    assert result.returncode == 0, result.stderr
    assert "С1" in result.stdout
    assert "$0.0200" in result.stdout
    assert "50%" in result.stdout
    assert "Хостинг и эмбеддинги на CPU" in result.stdout


def test_script_without_groups_covers_all_sessions(tmp_path):
    url = f"sqlite:///{tmp_path / 'all.db'}"
    engine, _ = prepare_database(url, Decimal("1"))
    engine.dispose()

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--database-url", url],
        capture_output=True,
        text=True,
        cwd=SCRIPT.parent.parent,
    )

    assert result.returncode == 0, result.stderr
    assert "Все" in result.stdout


def test_script_rejects_a_bad_group(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "С1=garbage"], capture_output=True, text=True
    )

    assert result.returncode == 2
    assert "не id сессии" in result.stderr
