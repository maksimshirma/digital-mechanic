from decimal import Decimal

import pytest

from app.db.bootstrap import prepare_database
from app.db.sessions import create_session
from app.journal.metrics import load_journals, session_metrics, summarize
from app.journal.recorder import JournalRecorder
from tests.agent_fixtures import CAR, LIMITS


def step(price, request_total, outcome="answer", tokens=(100, 10, 40)):
    return {
        "kind": "step",
        "outcome": outcome,
        "tokens": {"input": tokens[0], "output": tokens[1], "cached": tokens[2]},
        "price": {"step": price, "request_total": request_total, "session_total": None},
    }


def service(price, request_total):
    return {
        "kind": "service",
        "price": {"step": price, "request_total": request_total, "session_total": None},
    }


# Одна сессия, два обращения: диагностика (шаг, ML, ответ) и вопрос в чате
SESSION = [
    step(0.01, 0.01, "tool_calls"),
    service(0.01, 0.02),
    step(0.02, 0.04, "answer"),
    {"kind": "alert", "type": "repeat", "text": "повтор", "step": 1},
    step(0.03, 0.03, "answer"),
]


def test_session_cost_is_sum_of_steps_and_ml_calls():
    assert session_metrics(SESSION).cost == Decimal("0.07")


def test_answer_cost_is_request_total_at_the_closing_step():
    assert session_metrics(SESSION).answer_costs == [Decimal("0.04"), Decimal("0.03")]


def test_limit_step_closes_an_answer_and_error_step_does_not():
    journal = [step(0.01, 0.01, "limit"), step(0.0, 0.0, "error")]

    assert session_metrics(journal).answer_costs == [Decimal("0.01")]


def test_cached_share_is_cached_tokens_over_input_tokens():
    journal = [
        step(0.01, 0.01, "tool_calls", (100, 0, 25)),
        step(0.01, 0.02, "answer", (300, 0, 75)),
    ]

    assert summarize([journal]).cached_share == pytest.approx(0.25)


def test_summary_averages_over_sessions_and_answers():
    other = [step(0.05, 0.05, "answer")]

    summary = summarize([SESSION, other])

    assert summary.sessions == 2
    assert summary.answers == 3
    assert summary.avg_session_cost == Decimal("0.06")
    assert summary.avg_answer_cost == Decimal("0.04")


def test_empty_input_gives_zeros():
    summary = summarize([])

    assert (summary.sessions, summary.answers) == (0, 0)
    assert summary.avg_session_cost == 0
    assert summary.avg_answer_cost == 0
    assert summary.cached_share == 0.0


def test_session_without_steps_is_not_averaged():
    alerts_only = [{"kind": "alert", "type": "repeat", "text": "x", "step": None}]

    assert summarize([SESSION, alerts_only]).sessions == 1


def test_journals_loaded_from_database_feed_the_summary(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'm.db'}", Decimal("1"))
    ids = []
    for _ in range(2):
        with factory() as db:
            ids.append(create_session(db, CAR).id)
    for session_id in ids:
        recorder = JournalRecorder(factory, session_id, [], LIMITS)
        recorder.record(
            "step", {"outcome": "answer", "tokens": {"input": 10, "cached": 5}}, Decimal("0.02")
        )

    with factory() as db:
        both = summarize(load_journals(db))
        first = summarize(load_journals(db, [ids[0]]))
    engine.dispose()

    assert both.sessions == 2
    assert first.sessions == 1
    assert both.avg_session_cost == Decimal("0.02")
    assert both.cached_share == pytest.approx(0.5)
