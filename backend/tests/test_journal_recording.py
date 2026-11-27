import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.adapters.result import Attempt, Failure, FailureScenario, Ok
from app.agent.loop import AgentLoop
from app.agent.tools import build_registry
from app.db.bootstrap import prepare_database
from app.db.search import get_journal
from app.journal.alerts import AlertType, record_alert
from app.journal.recorder import JournalRecorder
from app.journal.services import JournaledMl, JournaledToir
from tests.agent_fixtures import LIMITS, ScriptedLlm, calls, make_context, say, tool_call

SECRET = "demo-code"


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'journal.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def build(factory, llm, max_steps=6, **context):
    tool_context = make_context(factory, **context)
    journal = JournalRecorder(factory, tool_context.session_id, [SECRET], LIMITS)
    adapters = replace(tool_context.adapters, ml=JournaledMl(tool_context.adapters.ml, journal))
    registry = build_registry(replace(tool_context, adapters=adapters))
    return AgentLoop(llm, registry, max_steps, "лимит", journal), tool_context.session_id


def run(loop):
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "Привет"}]
    return asyncio.run(loop.run(messages))


def journal(factory, session_id):
    with factory() as db:
        return [step.content for step in get_journal(db, session_id)]


def test_answer_step_has_contract_fields(factory):
    loop, session_id = build(factory, ScriptedLlm(say("Всё в норме")))

    run(loop)

    (step,) = journal(factory, session_id)
    assert step["kind"] == "step"
    assert step["model"] == "fake"
    assert step["tokens"] == {"input": 10, "output": 0, "cached": 0}
    assert step["thought"] == "Всё в норме"
    assert step["calls"] == []
    assert step["outcome"] == "answer"
    assert step["price"] == {"step": 1e-05, "request_total": 1e-05, "session_total": 1e-05}


def test_tool_step_keeps_call_and_whole_observation(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))
    loop, session_id = build(factory, llm)

    run(loop)

    entries = journal(factory, session_id)
    step = entries[0]
    assert step["outcome"] == "tool_calls"
    (call,) = step["calls"]
    assert call["name"] == "run_diagnostics"
    assert call["arguments"] == {}
    assert '"constraints"' in call["observation"]
    assert '"scenario"' not in call["observation"]
    assert entries[-1]["outcome"] == "answer"


def test_ml_call_is_journaled_after_the_step_that_made_it(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))
    loop, session_id = build(factory, llm)

    run(loop)

    entries = journal(factory, session_id)
    assert [entry["kind"] for entry in entries] == ["step", "service", "step"]
    service = entries[1]
    assert service["service"] == "ml"
    assert service["call"]["name"] == "diagnose"
    assert service["outcome"] == "ok"
    assert service["observation"]["status"] == "anomaly"


def test_failed_ml_call_is_journaled_as_error(factory):
    failure = Failure(FailureScenario.ML_UNAVAILABLE, "ML недоступен")
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))
    loop, session_id = build(factory, llm, ml_outcome=failure)

    run(loop)

    service = journal(factory, session_id)[1]
    assert service["outcome"] == "error"
    assert service["observation"]["scenario"] == "S42"


def test_positions_follow_each_other(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))
    loop, session_id = build(factory, llm)

    run(loop)

    with factory() as db:
        assert [step.position for step in get_journal(db, session_id)] == [1, 2, 3]


def test_last_step_outcome_is_limit(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Итог"))
    loop, session_id = build(factory, llm, max_steps=2)

    run(loop)

    assert journal(factory, session_id)[-1]["outcome"] == "limit"


def test_llm_failure_is_journaled_with_error(factory):
    class Broken:
        async def complete(self, messages, tools):
            raise RuntimeError("обрыв связи")

    loop, session_id = build(factory, Broken())

    with pytest.raises(RuntimeError):
        run(loop)

    (step,) = journal(factory, session_id)
    assert step["outcome"] == "error"
    assert step["error"] == "обрыв связи"
    assert step["model"] is None


def test_secret_in_model_text_is_masked(factory):
    loop, session_id = build(factory, ScriptedLlm(say(f"Код {SECRET} не называть")))

    run(loop)

    (step,) = journal(factory, session_id)
    assert SECRET not in str(step)
    assert "***" in step["thought"]


def test_toir_call_is_journaled(factory):
    class Toir:
        def __init__(self, outcome):
            self.outcome = outcome

        async def create_ticket(self, body):
            return self.outcome

    context = make_context(factory)
    recorder = JournalRecorder(factory, context.session_id, [SECRET], LIMITS)

    asyncio.run(JournaledToir(Toir(Ok("T-1")), recorder).create_ticket({"vehicle_id": "V1"}))
    failure = Failure(FailureScenario.TOIR_FAILED, "ТОиР недоступен")
    asyncio.run(JournaledToir(Toir(failure), recorder).create_ticket({"vehicle_id": "V1"}))

    ok, error = journal(factory, context.session_id)
    assert ok["service"] == "toir"
    assert ok["call"] == {"name": "create_ticket", "arguments": {"body": {"vehicle_id": "V1"}}}
    assert ok["observation"] == "T-1"
    assert ok["outcome"] == "ok"
    assert error["outcome"] == "error"
    assert error["observation"]["scenario"] == "S43"


def test_repeated_call_writes_repeat_alerts(factory):
    same = tool_call("c1", "run_diagnostics")
    llm = ScriptedLlm(
        calls(same),
        calls(tool_call("c2", "run_diagnostics")),
        calls(tool_call("c3", "run_diagnostics")),
        say("Итог"),
    )
    loop, session_id = build(factory, llm)

    run(loop)

    with factory() as db:
        steps = get_journal(db, session_id)
    alerts = [(step.position, step.content) for step in steps if step.content["kind"] == "alert"]
    assert [alert["type"] for _, alert in alerts] == ["repeat", "repeat"]
    assert "2-й раз" in alerts[0][1]["text"]
    assert "3-й раз" in alerts[1][1]["text"]
    by_position = {step.position: step.content for step in steps}
    for _, alert in alerts:
        assert by_position[alert["step"]]["kind"] == "step"
        assert alert["step"] is not None


def test_first_call_writes_no_alert(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))
    loop, session_id = build(factory, llm)

    run(loop)

    assert "alert" not in [entry["kind"] for entry in journal(factory, session_id)]


def test_hook_denied_alert_goes_to_last_step(factory):
    context = make_context(factory)
    recorder = JournalRecorder(factory, context.session_id, [SECRET], LIMITS)
    step = recorder.record("step", {"outcome": "answer"})

    record_alert(recorder, AlertType.HOOK_DENIED, "нарушения: references")

    _, alert = journal(factory, context.session_id)
    assert alert["kind"] == "alert"
    assert alert["type"] == "hook_denied"
    assert alert["text"] == "нарушения: references"
    assert alert["step"] == step


def test_budget_alert_type_and_explicit_step(factory):
    context = make_context(factory)
    recorder = JournalRecorder(factory, context.session_id, [SECRET], LIMITS)

    record_alert(recorder, AlertType.BUDGET, "бюджет превышен", step=7)

    (alert,) = journal(factory, context.session_id)
    assert alert == {"kind": "alert", "type": "budget", "text": "бюджет превышен", "step": 7}


def _paid(outcome: str = "200") -> Ok:
    from tests.agent_fixtures import ml_body

    return Ok(ml_body(), attempts=(Attempt(datetime.now(UTC), outcome),))


def prices(factory, session_id):
    return [entry["price"] for entry in journal(factory, session_id) if "price" in entry]


def test_ml_call_adds_ml_call_price_to_both_totals(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))
    loop, session_id = build(factory, llm, ml_outcome=_paid())

    run(loop)

    step, service, last = prices(factory, session_id)
    assert step["step"] == pytest.approx(1e-05)
    assert service["step"] == pytest.approx(0.01)
    assert service["request_total"] == pytest.approx(0.01001)
    assert service["session_total"] == pytest.approx(0.01001)
    assert last["request_total"] == pytest.approx(0.01002)
    assert last["session_total"] == pytest.approx(0.01002)


def test_ml_attempt_without_answer_is_not_charged(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))
    loop, session_id = build(factory, llm, ml_outcome=_paid("таймаут"))

    run(loop)

    assert prices(factory, session_id)[1]["step"] == 0


def test_usage_cost_from_provider_is_the_step_price(factory):
    from app.llm.types import LlmReply, Usage

    class Priced:
        async def complete(self, messages, tools):
            usage = Usage(prompt_tokens=10, cost_usd=0.5)
            return LlmReply(message=say("Ответ"), usage=usage, model="fake")

    loop, session_id = build(factory, Priced())

    run(loop)

    assert prices(factory, session_id)[0]["step"] == 0.5


def test_request_total_resets_with_new_request_but_session_total_continues(factory):
    loop, session_id = build(factory, ScriptedLlm(say("Первый")))
    run(loop)
    recorder = JournalRecorder(factory, session_id, [SECRET], LIMITS)
    again = AgentLoop(ScriptedLlm(say("Второй")), loop._tools, 6, "лимит", recorder)

    run(again)

    first, second = prices(factory, session_id)
    assert first["request_total"] == pytest.approx(1e-05)
    assert second["request_total"] == pytest.approx(1e-05)
    assert second["session_total"] == pytest.approx(2e-05)


def test_error_step_costs_nothing(factory):
    class Broken:
        async def complete(self, messages, tools):
            raise RuntimeError("обрыв")

    loop, session_id = build(factory, Broken())

    with pytest.raises(RuntimeError):
        run(loop)

    assert prices(factory, session_id) == [
        {"step": 0.0, "request_total": 0.0, "session_total": 0.0}
    ]


def test_alert_has_no_price(factory):
    context = make_context(factory)
    recorder = JournalRecorder(factory, context.session_id, [SECRET], LIMITS)

    record_alert(recorder, AlertType.REPEAT, "повтор")

    (alert,) = journal(factory, context.session_id)
    assert "price" not in alert


def _budget(value: str):
    return LIMITS.model_copy(update={"step_budget_usd": Decimal(value)})


def _build_with_limits(factory, llm, limits, **context):
    tool_context = make_context(factory, **context)
    journal = JournalRecorder(factory, tool_context.session_id, [SECRET], limits)
    adapters = replace(tool_context.adapters, ml=JournaledMl(tool_context.adapters.ml, journal))
    registry = build_registry(replace(tool_context, adapters=adapters))
    return AgentLoop(llm, registry, 6, "лимит", journal), tool_context.session_id


def test_default_budget_is_five_cents():
    from app.config.limits import LimitsConfig
    from app.config.loader import CONFIG_DIR
    from app.config.yaml_files import load_yaml_files

    files, errors = load_yaml_files(CONFIG_DIR, {"limits.yaml": LimitsConfig})

    assert not errors
    assert files["limits.yaml"].step_budget_usd == Decimal("0.05")


def test_budget_exceeded_writes_one_alert_and_loop_finishes(factory):
    llm = ScriptedLlm(
        calls(tool_call("c1", "run_diagnostics")),
        calls(tool_call("c2", "search_manual", query="F08")),
        say("Итог"),
    )
    loop, session_id = _build_with_limits(factory, llm, _budget("0.000015"))

    result = run(loop)

    entries = journal(factory, session_id)
    budget = [entry for entry in entries if entry["kind"] == "alert"]
    assert [entry["type"] for entry in budget] == ["budget"]
    assert "превысила бюджет" in budget[0]["text"]
    assert budget[0]["step"] is not None
    assert result.text == "Итог"
    assert entries[-1]["outcome"] == "answer"


def test_alert_follows_the_record_that_crossed_the_budget(factory):
    llm = ScriptedLlm(say("Один шаг"))
    loop, session_id = _build_with_limits(factory, llm, _budget("0.000005"))

    run(loop)

    kinds = [entry["kind"] for entry in journal(factory, session_id)]
    assert kinds == ["step", "alert"]


def test_no_alert_within_budget(factory):
    loop, session_id = build(factory, ScriptedLlm(say("Один шаг")))

    run(loop)

    assert "alert" not in [entry["kind"] for entry in journal(factory, session_id)]


def test_budget_is_per_request_a_new_recorder_alerts_again(factory):
    loop, session_id = _build_with_limits(factory, ScriptedLlm(say("Раз")), _budget("0.000005"))
    run(loop)
    recorder = JournalRecorder(factory, session_id, [SECRET], _budget("0.000005"))
    again = AgentLoop(ScriptedLlm(say("Два")), loop._tools, 6, "лимит", recorder)

    run(again)

    alerts = [entry for entry in journal(factory, session_id) if entry["kind"] == "alert"]
    assert len(alerts) == 2
