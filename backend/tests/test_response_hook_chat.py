import asyncio
from datetime import date
from decimal import Decimal

import pytest
import yaml

from app.agent.assembly import build_agent
from app.agent.chat_hook import finalize_chat
from app.agent.loop import AgentResult
from app.agent.quantities import UnitTable
from app.agent.search import FigureRef, Passage
from app.config.agent import AgentConfig
from app.config.loader import CONFIG_DIR
from app.config.texts import load_texts
from app.config.units import UnitsConfig
from app.db.bootstrap import prepare_database
from app.db.models import Document, DocumentCitation, DocumentStatus
from app.hooks.response import Fragment, ResponseHook, check_chat_answer
from tests.agent_fixtures import FakeSearch, ScriptedLlm, calls, make_context, say, tool_call
from tests.test_response_hook_verdict import SpyAlerts, search

TEXTS, _ = load_texts()
INSUFFICIENT = TEXTS["hook.insufficient"]
UNITS = UnitTable(
    UnitsConfig.model_validate(
        yaml.safe_load((CONFIG_DIR / "units.yaml").read_text(encoding="utf-8"))
    )
)
FRAGMENT = "Давление масла на холостом ходу не менее 0.5 MPa."
FRAGMENTS = [Fragment("ЯМЗ-236М2", 12, FRAGMENT)]
GOOD = "По руководству ЯМЗ-236М2, стр. 12, давление масла не менее 0,5 МПа."


def check(text, fragments=FRAGMENTS):
    return check_chat_answer(text, fragments, UNITS)


def test_reference_and_number_from_the_search_pass():
    result = check(GOOD)

    assert result.ok and result.cited == {("ЯМЗ-236М2", 12)}


def test_page_not_in_the_search_is_a_violation():
    result = check("ЯМЗ-236М2, стр. 13: давление не менее 0,5 МПа")

    assert result.bad_references == ["стр. 13"]


def test_page_without_a_document_title_is_a_violation():
    assert check("См. стр. 12.").bad_references == ["стр. 12"]


def test_document_outside_the_search_is_a_violation():
    assert check("По ЗМЗ-5234.10, стр. 12 всё нормально.").bad_references == ["стр. 12"]


def test_title_too_far_from_the_page_is_a_violation():
    far = "ЯМЗ-236М2 " + "и ещё слова " * 15 + ", стр. 12"

    assert check(far).bad_references == ["стр. 12"]


def test_number_not_in_cited_fragment_is_a_violation():
    result = check("ЯМЗ-236М2, стр. 12: давление не менее 0,9 МПа")

    assert result.bad_references == [] and [str(q) for q in result.bad_numbers] == ["0.9 МПа"]
    assert "0.9 МПа" in result.problem()


def test_number_with_unit_but_no_references_is_a_violation():
    assert [str(q) for q in check("Давление 0,5 МПа").bad_numbers] == ["0.5 МПа"]


def test_answer_without_found_fragments_needs_no_reference():
    assert check("Проверьте форсунки, шаг 3, код F08.", fragments=[]).ok


def test_answer_with_a_fact_from_the_manual_needs_a_reference():
    result = check("Проверьте форсунки, шаг 3, код F08.")

    assert result.missing_reference and not result.ok
    assert "без ссылки" in result.problem()


@pytest.mark.parametrize("text", ["В базе нет информации, рекомендую дефектовку.", INSUFFICIENT])
def test_no_information_answer_needs_no_reference(text):
    assert check(text).ok


def test_number_must_be_in_the_cited_page_not_in_other_pages():
    fragments = [*FRAGMENTS, Fragment("ЯМЗ-236М2", 13, "Зазор 0,15 mm")]

    result = check("ЯМЗ-236М2, стр. 12: зазор 0,15 мм", fragments)

    assert [str(q) for q in result.bad_numbers] == ["0.15 мм"]


def make_hook():
    cited: list[list[str]] = []
    alerts = SpyAlerts()
    return ResponseHook(UNITS, alerts, cited.append, INSUFFICIENT), alerts, cited


def chat_result(text: str) -> AgentResult:
    return AgentResult(text=text, steps=2, new_messages=[search(FRAGMENT)], conversation=[])


def run_chat(first: str, *repairs: str):
    hook, alerts, cited = make_hook()
    llm = ScriptedLlm(*(say(r) for r in repairs or ("не вызывалась",)))
    outcome = asyncio.run(finalize_chat(chat_result(first), llm, TEXTS, hook))
    return outcome, llm, alerts, cited


def test_valid_answer_is_unchanged_and_documents_are_cited():
    outcome, llm, alerts, cited = run_chat(GOOD)

    assert outcome.text == GOOD and llm.requests == [] and alerts.texts == []
    assert cited == [["ЯМЗ-236М2"]]


def test_violation_gets_one_regeneration_with_the_problem_in_the_request():
    bad = "ЯМЗ-236М2, стр. 99"

    outcome, llm, alerts, cited = run_chat(bad, GOOD)

    assert outcome.text == GOOD and len(llm.requests) == 1
    assert "стр. 99" in llm.requests[0][0][-1]["content"]
    assert llm.requests[0][1] is None
    assert len(alerts.texts) == 1 and alerts.texts[0].startswith("Ответ в чате не прошёл хук")
    assert cited == [["ЯМЗ-236М2"]]
    assert len(outcome.usages) == 1


def test_repeated_violation_replaces_the_whole_answer():
    bad = "ЯМЗ-236М2, стр. 99"

    outcome, llm, alerts, cited = run_chat(bad, bad)

    assert outcome.text == INSUFFICIENT and len(llm.requests) == 1
    assert len(alerts.texts) == 2 and alerts.texts[1].startswith("Ответ в чате заменён кодом")
    assert cited == []


def test_empty_regeneration_is_replaced_too():
    outcome, *_ = run_chat("Давление 0,5 МПа", "")

    assert outcome.text == INSUFFICIENT


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'chat.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def test_chat_through_the_agent_entry_uses_the_hook_and_writes_citations(factory):
    context = make_context(factory, search=FakeSearch([Passage("ЯМЗ-236М2", 12, FRAGMENT)]))
    with factory() as db:
        db.add(
            Document(
                id="doc-0",
                title="ЯМЗ-236М2",
                file_path="manuals/a.pdf",
                engine_models=["ЯМЗ-236М2"],
                file_hash="h",
                status=DocumentStatus.READY,
            )
        )
        db.commit()
    llm = ScriptedLlm(
        calls(tool_call("c1", "search_manual", query="давление масла")),
        say("ЯМЗ-236М2, стр. 12: не менее 0,9 МПа"),
        say(GOOD),
    )
    alerts = SpyAlerts()
    entry = build_agent(
        llm=llm,
        tool_context=context,
        texts=TEXTS,
        config=AgentConfig(max_steps=6, language="ru"),
        today=lambda: date(2026, 11, 26),
        units=UNITS,
        alerts=alerts,
    )

    result = asyncio.run(entry.ask("Какое давление масла?", []))

    assert result.text == GOOD
    assert len(alerts.texts) == 1
    with factory() as db:
        assert db.query(DocumentCitation).one().document_id == "doc-0"


def test_button_answer_is_not_checked_as_chat(factory):
    # Кнопка идёт через вердикт, а не через проверку ответа чата
    from tests.agent_fixtures import button_script

    context = make_context(factory, search=FakeSearch())
    llm = ScriptedLlm(*button_script(), say("не используется"))
    entry = build_agent(
        llm=llm,
        tool_context=context,
        texts=TEXTS,
        config=AgentConfig(max_steps=6, language="ru"),
        today=lambda: date(2026, 11, 26),
        units=UNITS,
        alerts=SpyAlerts(),
    )

    result = asyncio.run(entry.get_result([]))

    assert result.verdict is not None


def chat_entry(context, llm, alerts=None):
    return build_agent(
        llm=llm,
        tool_context=context,
        texts=TEXTS,
        config=AgentConfig(max_steps=6, language="ru"),
        today=lambda: date(2026, 11, 26),
        units=UNITS,
        alerts=alerts or SpyAlerts(),
    )


def test_opinion_without_a_search_is_searched_by_the_code_and_answered_again(factory):
    search = FakeSearch([Passage("ЯМЗ-236М2", 12, FRAGMENT)])
    context = make_context(factory, search=search)
    llm = ScriptedLlm(say("По-моему, двигатель в порядке, ездить можно."), say(GOOD))

    result = asyncio.run(chat_entry(context, llm).ask("Как думаешь, можно ездить?", []))

    assert result.text == GOOD
    assert search.queries == [("ЯМЗ-236М2", "Как думаешь, можно ездить?")]
    assert search.documents_asked == [None]
    forced = llm.requests[1]
    assert forced[1] is None
    assert forced[0][-1]["content"] == TEXTS["agent.search_first"]
    assert all("По-моему" not in str(m.get("content")) for m in forced[0])


def test_opinion_with_nothing_found_says_there_is_not_enough_data(factory):
    context = make_context(factory, search=FakeSearch([]))
    llm = ScriptedLlm(say("Думаю, это форсунки."), say("Думаю, всё же форсунки."))

    result = asyncio.run(chat_entry(context, llm).ask("Твоё мнение: что стучит?", []))

    assert result.text == INSUFFICIENT


def test_no_data_answer_and_photo_question_are_not_searched_again(factory):
    search = FakeSearch()
    context = make_context(factory, search=search)
    entry = chat_entry(context, ScriptedLlm(say("В базе нет информации, рекомендую дефектовку.")))

    asyncio.run(entry.ask("Можно ездить?", []))
    asyncio.run(entry.ask("Что на фото?", [], images=["data:image/png;base64,AAAA"]))

    assert search.queries == []


def test_shown_figures_come_with_the_chat_answer(factory):
    figure = FigureRef("doc-0~p0023-7", "Рис. 8. Проверка натяжения ремня", "ЯМЗ-236М2", 23)
    context = make_context(factory, search=FakeSearch(figures=[figure]))
    answer = "Рис. 8. Проверка натяжения ремня — ЯМЗ-236М2, стр. 23."
    llm = ScriptedLlm(calls(tool_call("c1", "show_figures", query="рис. 8")), say(answer))

    result = asyncio.run(chat_entry(context, llm).ask("Покажи рисунок 8", []))

    assert result.text == answer
    assert result.figures == [
        {
            "id": "doc-0~p0023-7",
            "caption": "Рис. 8. Проверка натяжения ремня",
            "document": "ЯМЗ-236М2",
            "page": 23,
        }
    ]
