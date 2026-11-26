"""Цена цикла по журналам демо-прогонов: таблица в консоль, README правится вручную.

Запуск из backend/:
    uv run python scripts/cost_report.py С1=DS-000001 С2=DS-000002 С3=DS-000003

Без аргументов считает по всем сессиям с журналом. База — `DATABASE_URL` из .env
(`--database-url` перекрывает его).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.limits import LimitsConfig  # noqa: E402
from app.config.loader import CONFIG_DIR  # noqa: E402
from app.config.settings import load_settings  # noqa: E402
from app.config.yaml_files import load_yaml_files  # noqa: E402
from app.db.engine import make_engine, make_session_factory  # noqa: E402
from app.journal.metrics import CostSummary, load_journals, summarize  # noqa: E402
from app.journal.report import TOTAL_LABEL, format_report, parse_groups  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("groups", nargs="*", help="сценарий=DS-000001,DS-000002")
    parser.add_argument("--database-url", help="вместо DATABASE_URL из .env")
    args = parser.parse_args(argv)

    try:
        groups = parse_groups(args.groups)
    except ValueError as error:
        parser.error(str(error))

    files, errors = load_yaml_files(CONFIG_DIR, {"limits.yaml": LimitsConfig})
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    limits = files["limits.yaml"]

    engine = make_engine(args.database_url or load_settings().database_url)
    rows: dict[str, CostSummary] = {}
    with make_session_factory(engine)() as db:
        for label, ids in groups.items():
            rows[label] = summarize(load_journals(db, ids))
        if not groups:
            rows[TOTAL_LABEL] = summarize(load_journals(db))
    engine.dispose()
    print(format_report(rows, limits))
    return 0


if __name__ == "__main__":
    sys.exit(main())
