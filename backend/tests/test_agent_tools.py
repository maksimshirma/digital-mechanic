import asyncio
import json
import re
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.agent.search import FigureRef, ManualSearch, Passage, UnavailableSearch
from app.agent.tools import build_registry
from app.db.bootstrap import prepare_database
from app.db.models import Check, Draft, Ticket
from tests.agent_fixtures import FakePost, FakeSearch, failure, make_context, ok, parse


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'agent.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def call(registry, name, args=None):
    return asyncio.run(registry.execute(name, args))


def count(factory, model) -> int:
    with factory() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_registry_has_exactly_four_tools_with_schemas(factory):
    registry = build_registry(make_context(factory))

    assert registry.names == [
        "run_diagnostics",
        "search_manual",
        "show_figures",
        "prepare_ticket_draft",
    ]
    schemas = {s["function"]["name"]: s["function"] for s in registry.schemas()}
    assert schemas["search_manual"]["parameters"]["required"] == ["query"]
    assert schemas["prepare_ticket_draft"]["parameters"]["required"] == [
        "conclusion",
        "operations",
    ]
    assert all(s["type"] == "function" for s in registry.schemas())


def test_diagnostics_returns_scenario_and_saves_the_check(factory):
    context = make_context(factory)
    registry = build_registry(context)

    observation = call(registry, "run_diagnostics")

    data = parse(observation.text)
    assert not observation.is_error
    assert "scenario" not in data and "S11" not in observation.text
    assert data["constraints"]["ticket"] == "offer"
    assert data["constraints"]["action_text"].startswith("Отклонение")
    assert set(data["constraints"]) == {"kind", "action_text", "ticket", "urgency"}
    assert context.decisions[-1].scenario == "S11"  # пример контракта: score 0.76, conf 0.73
    assert data["ml"]["anomaly_type"] == "F08"
    assert count(factory, Check) == 1


def test_diagnostics_marks_post_check_as_used(factory):
    post = FakePost()
    call(build_registry(make_context(factory, post=post)), "run_diagnostics")

    assert post.used == 1


def test_diagnostics_failure_gives_failure_scenario_and_no_check(factory):
    context = make_context(factory, ml_outcome=failure())
    registry = build_registry(context)

    observation = call(registry, "run_diagnostics")

    data = parse(observation.text)
    assert "scenario" not in data and "S42" not in observation.text
    assert context.decisions[-1].scenario == "S42"
    assert data["failure"]["reason"] == "ML недоступен"
    assert count(factory, Check) == 0


def test_diagnostics_without_recorded_checks_is_error_with_hint(factory):
    registry = build_registry(make_context(factory, post=FakePost(session_id=None)))

    observation = call(registry, "run_diagnostics")

    assert observation.is_error
    assert "новая запись" in parse(observation.text)["hint"]


def test_search_without_search_service_says_unavailable(factory):
    registry = build_registry(make_context(factory))

    observation = call(registry, "search_manual", {"query": "F08"})

    assert observation.is_error
    assert parse(observation.text)["error"] == "поиск недоступен"


def test_search_goes_through_the_search_interface(factory):
    search = FakeSearch()
    assert isinstance(search, ManualSearch) and not isinstance(UnavailableSearch(), FakeSearch)
    registry = build_registry(make_context(factory, search=search))

    data = parse(call(registry, "search_manual", {"query": "жёсткая работа"}).text)

    assert search.queries == [("ЯМЗ-236М2", "жёсткая работа")]
    assert data["passages"] == [
        {"source": "ЯМЗ-236М2, стр. 12", "document": "ЯМЗ-236М2", "page": 12, "text": "текст"}
    ]
    assert next(iter(data)) == "passages"
    assert data["engine_model"] == "ЯМЗ-236М2"


def test_search_without_matches_says_no_data_with_engine(factory):
    registry = build_registry(make_context(factory, search=FakeSearch([])))

    observation = call(registry, "search_manual", {"query": "жёсткая работа"})

    data = parse(observation.text)
    assert not observation.is_error
    assert data["passages"] == []
    assert data["no_data"] == "во всех руководствах на ЯМЗ-236М2 нет данных по «жёсткая работа»"
    assert "данных недостаточно" in data["hint"]


def test_search_in_one_manual_without_matches_asks_to_search_all(factory):
    registry = build_registry(make_context(factory, search=FakeSearch([])))

    data = parse(
        call(registry, "search_manual", {"query": "зазор", "document": "ЯМЗ-236М2 РК"}).text
    )

    assert data["no_data"] == "в руководстве «ЯМЗ-236М2 РК» нет данных по «зазор»"
    assert "без document" in data["hint"]


def test_show_figures_collects_found_figures_for_the_answer(factory):
    figure = FigureRef("doc-0~p0023-7", "Рис. 8. Проверка натяжения ремня", "ЯМЗ-236М2", 23)
    context = make_context(factory, search=FakeSearch(figures=[figure]))
    registry = build_registry(context)

    data = parse(call(registry, "show_figures", {"query": "рис. 8"}).text)
    call(registry, "show_figures", {"query": "натяжение ремня"})

    assert data["figures"] == [
        {
            "source": "ЯМЗ-236М2, стр. 23",
            "document": "ЯМЗ-236М2",
            "page": 23,
            "caption": "Рис. 8. Проверка натяжения ремня",
        }
    ]
    assert context.figures == [figure]


def test_show_figures_without_matches_says_no_figure(factory):
    context = make_context(factory, search=FakeSearch(figures=[]))

    data = parse(call(build_registry(context), "show_figures", {"query": "рис. 99"}).text)

    assert data["figures"] == [] and "нет рисунка" in data["no_data"]
    assert context.figures == []


def test_search_failure_is_an_error_different_from_no_data(factory):
    class Broken(FakeSearch):
        def search(self, engine_model, query):
            raise RuntimeError("индекс повреждён")

    registry = build_registry(make_context(factory, search=Broken()))

    observation = call(registry, "search_manual", {"query": "жёсткая работа"})

    data = parse(observation.text)
    assert observation.is_error
    assert data["error"] == "ошибка поиска, повтори"
    assert "no_data" not in data


def test_search_tool_has_no_engine_argument(factory):
    registry = build_registry(make_context(factory))
    schemas = {s["function"]["name"]: s["function"] for s in registry.schemas()}

    assert list(schemas["search_manual"]["parameters"]["properties"]) == ["query", "document"]
    assert schemas["search_manual"]["parameters"]["required"] == ["query"]


def test_draft_is_built_from_last_valid_check_and_not_sent(factory):
    registry = build_registry(make_context(factory))
    call(registry, "run_diagnostics")

    observation = call(
        registry,
        "prepare_ticket_draft",
        {
            "conclusion": "Жёсткая работа",
            "operations": ["Проверить форсунки"],
            "references": [{"manual": "ЯМЗ-236М2", "pdf_page": 12}],
        },
    )

    assert not observation.is_error
    with factory() as db:
        fields = db.scalar(select(Draft)).fields
    assert fields["anomaly_type"] == "F08"
    assert fields["session_id"] == "S-0005"
    assert fields["urgency"] == "medium"
    assert fields["references"] == [{"manual": "ЯМЗ-236М2", "pdf_page": 12}]
    assert count(factory, Ticket) == 0
    assert all("send" not in name and "ticket_create" not in name for name in registry.names)


def test_draft_without_check_is_error_with_hint(factory):
    registry = build_registry(make_context(factory))

    observation = call(registry, "prepare_ticket_draft", {"conclusion": "x", "operations": ["y"]})

    assert observation.is_error
    assert "run_diagnostics" in parse(observation.text)["hint"]
    assert count(factory, Draft) == 0


def test_draft_is_refused_when_scenario_forbids_ticket(factory):
    normal = ok(
        status="normal", anomaly_type=None, anomaly_title=None, anomaly_score=0.05, confidence=0.81
    )
    registry = build_registry(make_context(factory, ml_outcome=normal))
    call(registry, "run_diagnostics")

    observation = call(registry, "prepare_ticket_draft", {"conclusion": "x", "operations": ["y"]})

    assert observation.is_error
    assert count(factory, Draft) == 0
    assert "сценари" not in observation.text.lower() and "S00" not in observation.text


def test_tool_descriptions_do_not_mention_scenarios(factory):
    schemas = build_registry(make_context(factory)).schemas()
    text = json.dumps(schemas, ensure_ascii=False).lower()

    assert "сценари" not in text and not re.search(r"s\d\d", text)


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        ("no_such_tool", {}, "Доступные инструменты"),
        ("search_manual", {}, "Исправить аргументы"),
        ("search_manual", "{не json", "Исправить аргументы"),
        ("prepare_ticket_draft", {"conclusion": "x", "operations": []}, "Исправить аргументы"),
    ],
)
def test_tool_errors_come_back_as_text_with_hint(factory, name, args, expected):
    registry = build_registry(make_context(factory))

    observation = call(registry, name, args)

    assert observation.is_error
    assert expected in parse(observation.text)["hint"]


def test_unexpected_exception_becomes_error_text(factory):
    context = make_context(factory)
    context.adapters.ml.diagnose = None  # вызов упадёт TypeError
    registry = build_registry(context)

    observation = call(registry, "run_diagnostics")

    assert observation.is_error
    assert "Не повторять тот же вызов" in parse(observation.text)["hint"]


@pytest.mark.parametrize("changes", [{"status": "normal"}, {"status": "check_failed"}])
def test_draft_is_refused_for_normal_and_failed_checks(factory, changes):
    context = make_context(factory, ml_outcome=ok(**changes))
    registry = build_registry(context)
    call(registry, "run_diagnostics")

    observation = call(registry, "prepare_ticket_draft", {"conclusion": "x", "operations": ["y"]})

    assert observation.is_error and count(factory, Draft) == 0


def test_search_with_document_passes_the_exact_title_to_the_search(factory):
    search = FakeSearch()
    registry = build_registry(make_context(factory, search=search))

    call(registry, "search_manual", {"query": "момент", "document": "  ямз-236м2   рк "})

    assert search.documents_asked == ["ЯМЗ-236М2 РК"]


def test_search_without_document_asks_all_documents(factory):
    search = FakeSearch()
    registry = build_registry(make_context(factory, search=search))

    call(registry, "search_manual", {"query": "момент"})

    assert search.documents_asked == [None]


def test_unknown_document_is_a_tool_error_with_the_available_list(factory):
    search = FakeSearch()
    registry = build_registry(make_context(factory, search=search))

    observation = call(registry, "search_manual", {"query": "момент", "document": "ЗМЗ РК"})

    data = parse(observation.text)
    assert observation.is_error and data["error"] == "нет такого руководства для этого ТС"
    assert "ЯМЗ-236М2; ЯМЗ-236М2 РК" in data["hint"]
    assert search.queries == []


def test_no_data_with_document_names_the_document(factory):
    registry = build_registry(make_context(factory, search=FakeSearch([])))

    data = parse(
        call(registry, "search_manual", {"query": "момент", "document": "ЯМЗ-236М2 РК"}).text
    )

    assert data["no_data"] == "в руководстве «ЯМЗ-236М2 РК» нет данных по «момент»"


def test_tool_description_lists_the_manuals_of_the_vehicle_engine(factory):
    registry = build_registry(make_context(factory, search=FakeSearch()))
    schemas = {s["function"]["name"]: s["function"] for s in registry.schemas()}

    assert (
        "Руководства двигателя этого ТС: ЯМЗ-236М2; ЯМЗ-236М2 РК."
        in (schemas["search_manual"]["description"])
    )


def test_show_figures_prefers_pages_found_by_search_manual_in_this_turn(factory):
    figure = FigureRef("doc~p0023-1", "Рис. 8. Проверка", "ЯМЗ-236М2", 23)
    search = FakeSearch(
        passages=[Passage("ЯМЗ-236М2", 12, "текст"), Passage("ЯМЗ-236М2 РК", 40, "текст")],
        figures=[figure],
    )
    registry = build_registry(make_context(factory, search=search))

    call(registry, "show_figures", {"query": "рис. 8"})
    call(registry, "search_manual", {"query": "натяжение"})
    call(registry, "show_figures", {"query": "рис. 8"})

    assert search.preferred_pages == [
        frozenset(),
        frozenset({("ЯМЗ-236М2", 12), ("ЯМЗ-236М2 РК", 40)}),
    ]


def test_figure_search_failure_is_an_error_not_a_missing_figure(factory):
    class Broken(FakeSearch):
        def figures(self, *args, **kwargs):
            raise RuntimeError("индекс рисунков повреждён")

    registry = build_registry(make_context(factory, search=Broken()))

    observation = call(registry, "show_figures", {"query": "рис. 8"})

    data = parse(observation.text)
    assert observation.is_error and data["error"] == "ошибка поиска рисунков, повтори"
    assert "no_data" not in data


def test_show_figures_names_a_figure_without_caption_by_its_description(factory):
    figure = FigureRef("doc~p0032-1", "Снятие ремня. 4 Снять ролик", "ЯМЗ-536 РК", 32)
    registry = build_registry(make_context(factory, search=FakeSearch(figures=[figure])))

    data = parse(call(registry, "show_figures", {"query": "снятие ремня"}).text)

    assert data["figures"][0]["caption"] == "Снятие ремня. 4 Снять ролик"
