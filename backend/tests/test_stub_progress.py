from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.db.bootstrap import prepare_database
from app.db.history_import import RecordedCheck, RecordedVehicle, import_history
from app.db.models import Check, DiagnosticSession, StubProgress
from app.db.stub_progress import (
    EXHAUSTED_MESSAGE,
    issue_last_check,
    mark_used,
    pick_check,
    reset_progress,
)


def vehicle(vehicle_id: str, *checks: tuple[str, str]) -> RecordedVehicle:
    return RecordedVehicle(
        vehicle_id=vehicle_id,
        sessions=[
            RecordedCheck(session_id=session_id, checked_at=checked_at, status="normal")
            for session_id, checked_at in checks
        ],
    )


def play(session, vehicle):
    """Выдача с отметкой расхода: как после ответа ML 200."""
    outcome = issue_last_check(session, vehicle)
    if not outcome.exhausted:
        mark_used(session, vehicle.vehicle_id)
    return outcome


@pytest.fixture
def car():
    # Не по порядку: последняя определяется по checked_at, а не по позиции
    return vehicle(
        "M333YK47",
        ("S-0006", "2026-11-19T14:50:00+03:00"),
        ("S-0004", "2026-10-08T07:20:00+03:00"),
        ("S-0005", "2026-10-29T15:20:00+03:00"),
    )


@pytest.fixture
def other():
    return vehicle("P456AT178", ("S-0001", "2026-10-17T17:20:00+03:00"))


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'stub.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def test_first_play_returns_last_check_and_sets_flag(factory, car):
    with factory() as session:
        outcome = play(session, car)

        assert outcome.check.session_id == "S-0006"
        assert not outcome.exhausted
        assert session.get(StubProgress, "M333YK47").last_check_played is True


def test_second_play_is_exhausted(factory, car):
    with factory() as session:
        play(session, car)

        outcome = play(session, car)

    assert outcome.exhausted
    assert outcome.check is None
    assert EXHAUSTED_MESSAGE == "Записанные проверки этого ТС закончились"


def test_progress_survives_new_database_session(factory, car):
    with factory() as session:
        play(session, car)

    with factory() as session:
        assert play(session, car).exhausted


def test_vehicle_without_checks_is_exhausted(factory):
    with factory() as session:
        assert play(session, vehicle("EMPTY")).exhausted


def test_reset_one_vehicle_plays_last_check_again_and_keeps_others(factory, car, other):
    with factory() as session:
        play(session, car)
        play(session, other)

        reset_progress(session, "M333YK47")

        assert play(session, car).check.session_id == "S-0006"
        assert play(session, other).exhausted


def test_reset_all_resets_every_vehicle(factory, car, other):
    with factory() as session:
        play(session, car)
        play(session, other)

        reset_progress(session)

        assert not play(session, car).exhausted
        assert not play(session, other).exhausted


def test_reset_keeps_sessions_and_checks(factory, car):
    import_history(factory, [car])
    with factory() as session:
        play(session, car)
        before = (
            session.scalar(select(func.count()).select_from(DiagnosticSession)),
            session.scalar(select(func.count()).select_from(Check)),
        )

        reset_progress(session)
        reset_progress(session, "M333YK47")

        after = (
            session.scalar(select(func.count()).select_from(DiagnosticSession)),
            session.scalar(select(func.count()).select_from(Check)),
        )
    assert before == after == (2, 2)


def test_manual_pick_includes_imported_and_does_not_change_progress(factory, car):
    with factory() as session:
        assert pick_check(car, "S-0004").session_id == "S-0004"
        assert pick_check(car, "S-0006").session_id == "S-0006"
        assert session.get(StubProgress, "M333YK47") is None

        play(session, car)
        pick_check(car, "S-0005")

        assert session.get(StubProgress, "M333YK47").last_check_played is True


def test_manual_pick_of_unknown_check_fails(car):
    with pytest.raises(LookupError, match="S-9999"):
        pick_check(car, "S-9999")


def test_issue_changes_nothing_and_repeats_the_same_check(factory, car):
    with factory() as session:
        first = issue_last_check(session, car)
        second = issue_last_check(session, car)

        assert first.check.session_id == second.check.session_id == "S-0006"
        assert session.get(StubProgress, "M333YK47") is None


def test_mark_used_exhausts_and_is_idempotent(factory, car):
    with factory() as session:
        mark_used(session, "M333YK47")
        mark_used(session, "M333YK47")

        assert issue_last_check(session, car).exhausted
        assert session.get(StubProgress, "M333YK47").last_check_played is True
