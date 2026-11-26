from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select

from app.adapters.result import Attempt, Ok
from app.db.models import SpendKind, SpendRecord
from app.db.search import get_journal, parse_session_id
from tests.agent_fixtures import ScriptedLlm, button_script, make_adapters, ml_body
from tests.test_ticket_flow_e2e import DRAFT, call, env, stream_events  # noqa: F401


def prices_by_kind(journal: list[dict]) -> dict[str, Decimal]:
    totals = {"llm": Decimal(0), "ml": Decimal(0)}
    for entry in journal:
        if entry["kind"] == "step":
            totals["llm"] += Decimal(str(entry["price"]["step"]))
        elif entry["kind"] == "service" and entry["service"] == "ml":
            totals["ml"] += Decimal(str(entry["price"]["step"]))
    return totals


def test_spend_records_match_journal_prices_of_the_same_session(env):  # noqa: F811
    app, state, factory, sid = env
    paid = (Attempt(datetime.now(UTC), "500"), Attempt(datetime.now(UTC), "200"))
    state.adapters = replace(state.adapters, ml=make_adapters(Ok(ml_body(), paid)).ml)
    state.llm = ScriptedLlm(*button_script(), DRAFT)

    events = stream_events(
        call(app, "POST", f"/api/sessions/{sid}/agent/stream", json={"kind": "button"})
    )

    assert "done" in events
    number = parse_session_id(sid)
    with factory() as db:
        journal = [step.content for step in get_journal(db, number)]
        records = list(db.scalars(select(SpendRecord).where(SpendRecord.session_id == number)))
    spent = {
        kind: sum((r.cost_usd for r in records if r.kind is kind), Decimal(0))
        for kind in (SpendKind.LLM, SpendKind.ML)
    }
    journal_prices = prices_by_kind(journal)
    assert spent[SpendKind.LLM] > 0 and spent[SpendKind.ML] == Decimal("0.01")
    assert spent[SpendKind.LLM] == journal_prices["llm"]
    assert spent[SpendKind.ML] == journal_prices["ml"]
    # Сумма учёта — это накопленная цена сессии в последней записи журнала
    session_total = [e["price"]["session_total"] for e in journal if "price" in e][-1]
    assert sum(r.cost_usd for r in records) == Decimal(str(session_total))
