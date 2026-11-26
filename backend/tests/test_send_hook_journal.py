import json
from dataclasses import replace
from decimal import Decimal

import pytest

from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.models import JournalStep
from app.db.sessions import create_session
from app.db.tickets import confirm_draft, save_draft
from app.hooks.send import journal_references, verify_ticket
from tests.agent_fixtures import TICKET_TEMPLATE
from tests.rules_fixtures import stored

VEHICLE = "M333YK47"
ENGINE = "ЯМЗ-236М2"
TEXTS, _ = load_texts()
OFFER = replace(stored("S11"), ticket="offer", urgency="medium")
FIELDS = {
    "vehicle_id": VEHICLE,
    "session_id": "S-0005",
    "anomaly_type": "F08",
    "conclusion": "Жёсткая работа форсунок",
    "urgency": "medium",
    "operations": ["Проверить форсунки"],
    "spare_parts": [],
    "references": [{"manual": ENGINE, "pdf_page": 12}],
}


class SpyAlerts:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def hook_denied(self, text: str) -> None:
        self.texts.append(text)


def search_call(passages, engine=ENGINE, wrap=None, as_text=True):
    observation = {"engine_model": engine, "passages": passages}
    if wrap == "repeat":
        observation = {"warning": "уже был", "result": observation}
    return {
        "name": "search_manual",
        "arguments": {"query": "F08"},
        "observation": json.dumps(observation, ensure_ascii=False) if as_text else observation,
    }


def passage(page, document=ENGINE):
    return {"document": document, "page": page, "text": "текст"}


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'jr.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


@pytest.fixture
def session(db):
    created = create_session(db, VEHICLE)
    add_check(
        db,
        created,
        {"vehicle_id": VEHICLE, "session_id": "S-0005", "status": "anomaly", "anomaly_type": "F08"},
        OFFER,
    )
    return created


def journal(db, session, *entries):
    for position, content in enumerate(entries, start=1):
        db.add(JournalStep(session_id=session.id, position=position, content=content))
    db.commit()


def step(*calls):
    return {"kind": "step", "calls": list(calls), "outcome": "answer"}


def confirmed(db, session, references=None):
    fields = {**FIELDS, **({"references": references} if references is not None else {})}
    draft = save_draft(db, session, fields)
    confirm_draft(db, session)
    confirm_draft(db, session)
    return draft


def verify(db, session, draft, alerts=None):
    alerts = alerts or SpyAlerts()
    violations = verify_ticket(db, session, draft, TICKET_TEMPLATE, TEXTS, ENGINE, alerts)
    return [v.code for v in violations], alerts


def test_reference_from_a_search_of_this_session_passes(db, session):
    journal(db, session, step(search_call([passage(12), passage(13)])))

    codes, alerts = verify(db, session, confirmed(db, session))

    assert codes == [] and alerts.texts == []


def test_reference_from_another_message_of_the_session_passes(db, session):
    journal(
        db,
        session,
        step(search_call([passage(3)])),
        step({"name": "run_diagnostics", "arguments": {}, "observation": "{}"}),
        step(search_call([passage(12)], as_text=False)),
    )

    assert verify(db, session, confirmed(db, session))[0] == []


def test_reference_not_in_any_search_is_refused_and_alerted(db, session):
    journal(db, session, step(search_call([passage(13)])))

    codes, alerts = verify(db, session, confirmed(db, session))

    assert codes == ["reference_not_found"]
    assert alerts.texts == ["Отказ перед отправкой заявки: reference_not_found"]


def test_document_must_match_too(db, session):
    journal(db, session, step(search_call([passage(12, document="ЗМЗ-5234.10")])))

    assert verify(db, session, confirmed(db, session))[0] == ["reference_not_found"]


def test_search_by_another_engine_does_not_count(db, session):
    journal(db, session, step(search_call([passage(12)], engine="ЗМЗ-5234.10")))

    assert verify(db, session, confirmed(db, session))[0] == ["reference_not_found"]


def test_no_search_in_journal_means_no_references_found(db, session):
    assert verify(db, session, confirmed(db, session))[0] == ["reference_not_found"]


def test_repeat_warning_wrapper_is_unwrapped(db, session):
    journal(db, session, step(search_call([passage(12)], wrap="repeat")))

    assert verify(db, session, confirmed(db, session))[0] == []


def test_error_observations_and_non_steps_are_ignored(db, session):
    journal(
        db,
        session,
        step({"name": "search_manual", "arguments": {}, "observation": '{"error": "x"}'}),
        step({"name": "search_manual", "arguments": {}, "observation": "не json"}),
        {"kind": "service", "call": {"name": "diagnose"}, "observation": {"passages": []}},
        {"kind": "alert", "type": "repeat", "text": "t", "step": 1},
    )

    assert journal_references(db, session.id, ENGINE) == set()


def test_other_sessions_journals_do_not_count(db, session):
    other = create_session(db, "A111AA47")
    journal(db, other, step(search_call([passage(12)])))

    assert journal_references(db, session.id, ENGINE) == set()


def test_alert_lists_every_violation_code(db, session):
    draft = save_draft(db, session, {**FIELDS, "references": [], "urgency": "x"})

    codes, alerts = verify(db, session, draft)

    assert codes == ["not_confirmed", "reference_not_found", "invalid_edit"]
    assert alerts.texts == [
        "Отказ перед отправкой заявки: not_confirmed, reference_not_found, invalid_edit"
    ]
