from dataclasses import replace
from decimal import Decimal

import pytest

from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.sessions import create_session
from app.db.tickets import confirm_draft, edit_draft, save_draft
from app.hooks.send import check_ticket
from tests.agent_fixtures import TICKET_TEMPLATE
from tests.rules_fixtures import stored

VEHICLE = "M333YK47"
TEXTS, _ = load_texts()
OFFER = replace(stored("S11"), ticket="offer", urgency="medium")
GOOD = {
    "vehicle_id": VEHICLE,
    "session_id": "S-0005",
    "anomaly_type": "F08",
    "conclusion": "Жёсткая работа форсунок: давление топлива ниже нормы",
    "urgency": "medium",
    "operations": ["Проверить форсунки"],
    "spare_parts": [],
    "references": [{"manual": "ЯМЗ-236М2", "pdf_page": 12}],
}


def ml(anomaly_type: str | None = "F08") -> dict:
    return {
        "vehicle_id": VEHICLE,
        "session_id": "S-0005",
        "status": "anomaly",
        "anomaly_type": anomaly_type,
    }


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'hook.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


@pytest.fixture
def session(db):
    created = create_session(db, VEHICLE)
    add_check(db, created, ml(), OFFER)
    return created


def confirmed_draft(db, session, fields=None):
    draft = save_draft(db, session, {**GOOD, **(fields or {})})
    confirm_draft(db, session)
    confirm_draft(db, session)
    return draft


def codes(db, session, draft, found=None) -> list[str]:
    violations = check_ticket(db, session, draft, TICKET_TEMPLATE, TEXTS, found)
    assert all(v.message for v in violations)
    return [v.code for v in violations]


def test_valid_confirmed_draft_passes(db, session):
    assert codes(db, session, confirmed_draft(db, session)) == []


def test_without_two_confirmations_is_refused(db, session):
    draft = save_draft(db, session, dict(GOOD))
    assert codes(db, session, draft) == ["not_confirmed"]
    confirm_draft(db, session)
    assert codes(db, session, draft) == ["not_confirmed"]
    confirm_draft(db, session)
    assert codes(db, session, draft) == []


def test_scenario_without_ticket_is_refused(db):
    created = create_session(db, VEHICLE)
    add_check(db, created, ml(), stored("S14"))

    violations = check_ticket(db, created, confirmed_draft(db, created), TICKET_TEMPLATE, TEXTS)

    assert [v.code for v in violations] == ["ticket_not_allowed"]
    assert violations[0].message == "По этой проверке заявка не предусмотрена."


def test_anomaly_type_must_match_ml_response(db, session):
    draft = confirmed_draft(db, session, {"anomaly_type": "F01"})

    assert codes(db, session, draft) == ["anomaly_mismatch"]


@pytest.mark.parametrize("references", [[], None, [{"manual": "ЯМЗ", "pdf_page": 0}], ["x"]])
def test_empty_or_malformed_references_are_refused(db, session, references):
    draft = confirmed_draft(db, session, {"references": references})

    assert codes(db, session, draft) == ["reference_not_found"]


def test_references_outside_found_are_refused(db, session):
    draft = confirmed_draft(db, session)

    assert codes(db, session, draft, found={("ЯМЗ-236М2", 12)}) == []
    assert codes(db, session, draft, found={("ЯМЗ-236М2", 13)}) == ["reference_not_found"]


@pytest.mark.parametrize(
    "change",
    [
        {"urgency": "urgent"},
        {"urgency": None},
        {"operations": []},
        {"operations": ["  "]},
        {"conclusion": "  "},
    ],
)
def test_invalid_edit_is_refused(db, session, change):
    draft = confirmed_draft(db, session)
    edit_draft(db, session, change)

    assert codes(db, session, draft) == ["invalid_edit"]


@pytest.mark.parametrize(
    "change",
    [
        {"conclusion": "я" * 301},
        {"operations": ["Проверить"] * 11},
        {"operations": ["я" * 151]},
    ],
)
def test_too_long_is_refused_with_limits_in_message(db, session, change):
    draft = confirmed_draft(db, session)
    edit_draft(db, session, change)

    violations = check_ticket(db, session, draft, TICKET_TEMPLATE, TEXTS)

    assert [v.code for v in violations] == ["too_long"]
    assert "300" in violations[0].message and "150" in violations[0].message


def test_every_violation_is_collected(db):
    created = create_session(db, VEHICLE)
    add_check(db, created, ml(), stored("S00"))
    draft = save_draft(
        db, created, {**GOOD, "anomaly_type": "F01", "references": [], "urgency": "x"}
    )

    assert codes(db, created, draft) == [
        "not_confirmed",
        "ticket_not_allowed",
        "anomaly_mismatch",
        "reference_not_found",
        "invalid_edit",
    ]


def test_message_comes_from_dictionary(db, session):
    draft = save_draft(db, session, dict(GOOD))

    (violation,) = check_ticket(db, session, draft, TICKET_TEMPLATE, TEXTS)

    assert violation.message == TEXTS["ticket.violation.not_confirmed"]


@pytest.mark.parametrize("scenario", ["S14", "S19", "S20"])
def test_draft_without_references_passes_when_the_manual_has_no_data(db, scenario):
    created = create_session(db, VEHICLE)
    add_check(db, created, ml(), replace(stored(scenario), ticket="offer", urgency="medium"))
    draft = save_draft(db, created, {**GOOD, "references": [], "spare_parts": []})
    confirm_draft(db, created)
    confirm_draft(db, created)

    assert codes(db, created, draft) == []


def test_draft_without_references_is_refused_when_the_manual_has_data(db, session):
    draft = confirmed_draft(db, session, {"references": []})

    assert codes(db, session, draft) == ["reference_not_found"]
