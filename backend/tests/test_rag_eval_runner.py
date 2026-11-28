from datetime import datetime

import pytest

from app.agent.search import Passage
from app.rag.evaluate.dataset import Question, load_dataset
from app.rag.evaluate.report import SplitReport, render_report
from app.rag.evaluate.retrieval import RetrievalOutcome, retrieval_metrics, run_retrieval
from app.rag.evaluate.runner import (
    ManifestDocuments,
    evaluate_retrieval,
    parse_args,
    run,
    split_names,
)

DOCS = {"A РЭ": ("A",), "B РЭ": ("B",)}
TUNE = load_dataset().by_split("tune")
CONTROL = load_dataset().by_split("control")


def without_figures(questions):
    """Вопросы «покажи рисунок» идут в поиск рисунков, а не в поиск фрагментов и к агенту."""
    return [q for q in questions if "figure" not in q.tags]


def question(type_="answer", engine="A", doc="A РЭ", page=10, **extra) -> Question:
    fields = {
        "id": "q",
        "question": "вопрос",
        "type": type_,
        "engine_model": engine,
        "split": "tune",
        "doc": doc,
        "page": page,
    }
    if type_ == "answer":
        fields["kind"] = "norm"
    return Question(**fields | extra)


class FakeSearch:
    available = True

    def __init__(self, by_question: dict[str, list[Passage]] | None = None) -> None:
        self.by_question = by_question or {}
        self.calls: list[tuple[str, str]] = []
        self.figure_calls: list[tuple[str, str]] = []

    def search(self, engine_model, query):
        self.calls.append((engine_model, query))
        return self.by_question.get(query, [])

    def figures(self, engine_model, query, document=None, prefer_pages=()):
        self.figure_calls.append((engine_model, query))
        return []


def test_hit_needs_exact_document_and_page():
    q = question()

    assert RetrievalOutcome(q, [Passage("A РЭ", 10, "t")]).hit
    assert not RetrievalOutcome(q, [Passage("A РЭ", 11, "t")]).hit
    assert not RetrievalOutcome(q, [Passage("B РЭ", 10, "t")]).hit
    assert not RetrievalOutcome(q, []).hit


def test_foreign_passages_are_those_of_other_engines():
    outcome = RetrievalOutcome(question(), [Passage("A РЭ", 1, "t"), Passage("B РЭ", 2, "t")])

    assert [p.document for p in outcome.foreign(DOCS)] == ["B РЭ"]


def test_metrics_count_recall_empty_and_foreign():
    outcomes = [
        RetrievalOutcome(question(), [Passage("A РЭ", 10, "t")]),
        RetrievalOutcome(question(page=20), [Passage("A РЭ", 11, "t"), Passage("B РЭ", 1, "t")]),
        RetrievalOutcome(question("trap", doc="B РЭ"), []),
        RetrievalOutcome(question("trap", doc="B РЭ"), [Passage("A РЭ", 1, "t")]),
        RetrievalOutcome(question("no_answer", doc=None, page=None), []),
    ]

    m = retrieval_metrics(outcomes, DOCS, 5)

    assert (m.answered, m.hits, m.recall) == (2, 1, 0.5)
    assert (m.traps, m.traps_empty) == (2, 1)
    assert (m.no_answer, m.no_answer_empty) == (1, 1)
    assert m.foreign_passages == 1


def test_recall_is_none_without_answerable_questions():
    m = retrieval_metrics(
        [RetrievalOutcome(question("no_answer", doc=None, page=None), [])], DOCS, 5
    )

    assert m.recall is None


def test_run_retrieval_asks_search_with_session_engine():
    search = FakeSearch()

    run_retrieval([question(engine="B", doc="B РЭ")], search)

    assert search.calls == [("B", "вопрос")]


def test_split_names():
    assert split_names("all") == ["tune", "control"]
    assert split_names("control") == ["control"]


def test_manifest_documents_filter_by_engine():
    from app.config.manuals import ManualsConfig
    from app.rag.starter import starter_document_id

    manuals = ManualsConfig.model_validate(
        {
            "manuals": [
                {"file": "a.pdf", "title": "A РЭ", "engine_models": ["A"]},
                {"file": "b.pdf", "title": "B РЭ", "engine_models": ["B", "C"]},
            ]
        }
    )

    assert ManifestDocuments(manuals).searchable_documents("C") == {
        starter_document_id("b.pdf"): "B РЭ"
    }
    assert ManifestDocuments(manuals).searchable_documents("Z") == {}


def test_report_has_metrics_per_split():
    m = retrieval_metrics([RetrievalOutcome(question(), [Passage("A РЭ", 10, "t")])], DOCS, 5)

    text = render_report(
        [SplitReport("tune", 1, m), SplitReport("control", 1, m)],
        {"k": "5"},
        datetime(2026, 11, 27, 12, 0, 0),
    )

    assert "## tune (1 вопросов)" in text and "## control (1 вопросов)" in text
    assert text.count("recall@5 (вопросы с ответом) | 1.00 (1/1)") == 2
    assert "фрагменты чужого двигателя | 0" in text
    assert "- k: 5" in text


@pytest.fixture
def no_index(tmp_path):
    def factory(manuals, rag, params, source_dir, output_dir):
        factory.params = params
        return FakeSearch()

    return factory


def test_command_runs_dataset_and_writes_report(tmp_path, no_index):
    args = parse_args(
        ["--output-dir", str(tmp_path), "--threshold", "0.7", "--top-k", "3", "--retrieval-only"]
    )

    text = run(args, search_factory=no_index)

    [written] = tmp_path.glob("report-*.md")
    assert written.read_text(encoding="utf-8") == text
    assert (
        f"## tune ({len(TUNE)} вопросов)" in text
        and f"## control ({len(CONTROL)} вопросов)" in text
    )
    assert "recall@3" in text
    assert (no_index.params.threshold, no_index.params.k) == (0.7, 3)


def test_command_takes_defaults_from_config_and_one_split(tmp_path, no_index):
    args = parse_args(["--output-dir", str(tmp_path), "--split", "control", "--retrieval-only"])

    text = run(args, search_factory=no_index)

    assert f"## control ({len(CONTROL)} вопросов)" in text and "## tune" not in text
    assert (no_index.params.threshold, no_index.params.k) == (0.8, 5)


def test_command_refuses_invalid_dataset(tmp_path, no_index):
    broken = tmp_path / "broken.yaml"
    broken.write_text("questions: []\n", encoding="utf-8")
    args = parse_args(["--output-dir", str(tmp_path), "--dataset", str(broken), "--retrieval-only"])

    with pytest.raises(SystemExit, match="набор не прошёл проверку"):
        run(args, search_factory=no_index)


def test_evaluate_retrieval_uses_all_questions_of_split():
    dataset = load_dataset()
    search = FakeSearch()

    reports = evaluate_retrieval(dataset, "control", search, DOCS, 5)

    assert [r.questions for r in reports] == [len(CONTROL)]
    assert len(search.calls) == len(without_figures(CONTROL))
    assert len(search.figure_calls) == len(CONTROL) - len(without_figures(CONTROL))


class FakeEvaluator:
    """Судья одобряет всё, агент отказывает на ловушках и вопросах без ответа."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def evaluate(self, questions):
        from app.rag.evaluate.answer_metrics import AnswerOutcome
        from app.rag.evaluate.answers import AgentAnswer
        from app.rag.evaluate.judge import Verdict

        self.asked += [q.id for q in questions]
        return [
            AnswerOutcome(q, AgentAnswer("ответ"), Verdict(True, True, q.type.value != "answer"))
            for q in questions
        ]


def test_command_with_agent_adds_answer_metrics_per_split(tmp_path, no_index):
    evaluator = FakeEvaluator()
    seen = {}

    def factory(config, manuals, search, params, source_dir, output_dir, *, read_cache, **_):
        seen["read_cache"] = read_cache
        return evaluator

    args = parse_args(["--output-dir", str(tmp_path), "--no-cache"])

    text = run(args, search_factory=no_index, evaluator_factory=factory)

    assert seen == {"read_cache": False}
    assert len(evaluator.asked) == len(without_figures(TUNE)) + len(without_figures(CONTROL))
    for split in (without_figures(TUNE), without_figures(CONTROL)):
        answers = sum(q.type == "answer" for q in split)
        assert f"correctness (вопросы с ответом) | 1.00 ({answers}/{answers})" in text
        refusals = len(split) - answers
        assert f"refusal (ловушки и вопросы без ответа) | 1.00 ({refusals}/{refusals})" in text
    assert "ответы агента: да" in text


def test_command_reads_cache_by_default(tmp_path, no_index):
    seen = {}

    def factory(config, manuals, search, params, source_dir, output_dir, *, read_cache, **_):
        seen["read_cache"] = read_cache
        return FakeEvaluator()

    run(parse_args(["--output-dir", str(tmp_path), "--split", "control"]), no_index, factory)

    assert seen == {"read_cache": True}


def test_retrieval_only_does_not_build_evaluator(tmp_path, no_index):
    def factory(*args, **kwargs):
        raise AssertionError("судья не нужен")

    text = run(parse_args(["--output-dir", str(tmp_path), "--retrieval-only"]), no_index, factory)

    assert "ответы агента: нет (--retrieval-only)" in text and "correctness" not in text


def _index_check_fixture(tmp_path):
    import numpy as np

    from app.config.manuals import ManualsConfig
    from app.rag.starter import starter_document_id
    from app.rag.store import NumpyBm25Store
    from app.rag.types import Chunk
    from tests.pdf_fixtures import make_pdf

    source = tmp_path / "src"
    source.mkdir()
    body = "w " * 40
    make_pdf(source / "a.pdf", [body, body, "short"])  # на третьей странице слов мало
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": "a.pdf", "title": "A РЭ", "engine_models": ["A"]}]}
    )
    store = NumpyBm25Store(tmp_path / "index")
    doc = starter_document_id("a.pdf")
    chunks = [
        Chunk("text", doc, 1, "", ("A",)),
        Chunk("a | b", doc, 1, "", ("A",), is_table=True),
    ]
    store.add_document(chunks, np.ones((2, 3), dtype=np.float32))
    return manuals, source, store


def test_index_check_lists_lost_text_pages_and_table_chunks(tmp_path):
    from app.rag.evaluate.index_check import check_index, render_index_check, text_pages

    manuals, source, store = _index_check_fixture(tmp_path)

    assert text_pages(source / "a.pdf") == [1, 2]
    [check] = check_index(manuals, source, store)

    assert (check.title, check.text_pages, check.lost_pages, check.table_chunks) == (
        "A РЭ",
        2,
        [2],
        1,
    )
    assert "| A РЭ | 2 | 1 (2…) | 1 |" in render_index_check([check])


def test_index_check_flag_prints_the_table_without_running_the_set(tmp_path, monkeypatch):
    import app.rag.evaluate.runner as runner_module
    from app.rag.evaluate.index_check import check_index

    manuals, source, store = _index_check_fixture(tmp_path)
    seen = {}

    def index_factory(manuals_, rag, source_dir, output_dir):
        seen["output"] = output_dir
        return store, None

    # Папка руководств в .env — другая: проверяем разметку на PDF фикстуры
    monkeypatch.setattr(
        runner_module, "check_index", lambda m, s, st: check_index(manuals, source, st)
    )

    text = run(
        parse_args(["--index-check", "--output-dir", str(tmp_path)]), index_factory=index_factory
    )

    assert "Табличных фрагментов" in text and "| A РЭ | 2 | 1 (2…) | 1 |" in text
    assert seen["output"] == tmp_path


def test_hit_counts_any_of_the_references():
    q = question(alt=[{"doc": "B РЭ", "page": 3}])

    assert RetrievalOutcome(q, [Passage("B РЭ", 3, "t")]).hit
    assert RetrievalOutcome(q, [Passage("A РЭ", 10, "t")]).hit
    assert not RetrievalOutcome(q, [Passage("B РЭ", 4, "t")]).hit


def test_table_recall_counts_only_questions_tagged_table():
    outcomes = [
        RetrievalOutcome(question(tags=["table"]), [Passage("A РЭ", 10, "t")]),
        RetrievalOutcome(question(tags=["table"], page=20), [Passage("A РЭ", 10, "t")]),
        RetrievalOutcome(question(), []),
    ]

    m = retrieval_metrics(outcomes, DOCS, 5)

    assert (m.table_answered, m.table_hits, m.table_recall) == (2, 1, 0.5)
    assert (m.answered, m.hits) == (3, 1)


def test_report_shows_table_recall_only_when_there_are_table_questions():
    with_tables = retrieval_metrics(
        [RetrievalOutcome(question(tags=["table"]), [Passage("A РЭ", 10, "t")])], DOCS, 5
    )
    without = retrieval_metrics([RetrievalOutcome(question(), [])], DOCS, 5)
    when = datetime(2026, 1, 1)

    assert "recall@5 на табличных вопросах | 1.00 (1/1)" in render_report(
        [SplitReport("tune", 1, with_tables)], {}, when
    )
    assert "табличных" not in render_report([SplitReport("tune", 1, without)], {}, when)


def test_report_shows_document_choice_share_when_there_are_such_questions():
    from app.rag.evaluate.answer_metrics import AnswerMetrics

    metrics = AnswerMetrics(
        questions=2,
        errors=0,
        answerable=2,
        correct=1,
        judged=2,
        faithful=2,
        must_refuse=0,
        refused=0,
        false_refusals=0,
        foreign_references=0,
        prompt_tokens=0,
        completion_tokens=0,
        document_questions=2,
        document_used=1,
    )
    retrieval = retrieval_metrics([], DOCS, 5)

    text = render_report([SplitReport("tune", 2, retrieval, metrics)], {}, datetime(2026, 1, 1))

    assert "ответ по запрошенному руководству | 0.50 (1/2)" in text


class FigureSearch(FakeSearch):
    """Поиск рисунков: что вернуть на какой вопрос."""

    def __init__(self, figures_by_question=None, **kwargs):
        super().__init__(**kwargs)
        self.figures_by_question = figures_by_question or {}

    def figures(self, engine_model, query, document=None, prefer_pages=()):
        self.figure_calls.append((engine_model, query))
        return self.figures_by_question.get(query, [])


def figure_question(text, page=23, qid="f1", doc="A РЭ", **extra):
    return question(doc=doc, page=page, id=qid, tags=["figure"], question=text, **extra)


def test_figure_outcome_hits_when_a_shown_figure_is_on_a_reference_page():
    from app.agent.search import FigureRef
    from app.rag.evaluate.retrieval import FigureOutcome

    q = figure_question("покажи рис. 8", alt=[{"doc": "B РЭ", "page": 5}])
    here = FigureRef("d~p0023-1", "Рис. 8", "A РЭ", 23)
    other = FigureRef("d~p0005-1", "Рис. 8", "B РЭ", 5)
    wrong = FigureRef("d~p0024-1", "Рис. 9", "A РЭ", 24)

    assert FigureOutcome(q, [wrong, here]).hit
    assert FigureOutcome(q, [other]).hit  # запасной эталон
    assert not FigureOutcome(q, [wrong]).hit
    assert not FigureOutcome(q, []).hit


def test_figure_metrics_count_questions_and_hits_apart_from_text_metrics():
    from app.agent.search import FigureRef
    from app.rag.evaluate.retrieval import FigureOutcome

    shown = FigureRef("d~p0023-1", "Рис. 8", "A РЭ", 23)
    outcomes = [
        FigureOutcome(figure_question("покажи рис. 8"), [shown]),
        FigureOutcome(figure_question("покажи рис. 9", page=40), [shown]),
    ]

    m = retrieval_metrics([], DOCS, 5, outcomes)

    assert (m.figure_questions, m.figure_hits, m.figure_recall) == (2, 1, 0.5)
    assert (m.answered, m.hits) == (0, 0)  # на recall фрагментов рисунки не влияют


def test_report_shows_figure_recall_only_when_there_are_figure_questions():
    from app.agent.search import FigureRef
    from app.rag.evaluate.retrieval import FigureOutcome

    shown = FigureRef("d~p0023-1", "Рис. 8", "A РЭ", 23)
    with_figures = retrieval_metrics(
        [], DOCS, 5, [FigureOutcome(figure_question("покажи рис. 8"), [shown])]
    )
    when = datetime(2026, 1, 1)

    text = render_report([SplitReport("control", 1, with_figures)], {}, when)

    assert "рисунок с эталонной страницы среди показанных | 1.00 (1/1)" in text
    assert "рисунок с эталонной" not in render_report(
        [SplitReport("control", 1, retrieval_metrics([], DOCS, 5))], {}, when
    )


def test_figure_questions_go_to_figure_search_not_to_text_search_or_agent():
    from app.rag.evaluate.dataset import Dataset

    text_question = question(id="t1")
    figure = figure_question("покажи рис. 8")
    dataset = Dataset(questions=[text_question, figure])
    search = FigureSearch()
    evaluator = FakeEvaluator()

    reports = evaluate_retrieval(dataset, "tune", search, DOCS, 5, evaluator)

    assert [q for _, q in search.calls] == [text_question.question]
    assert [q for _, q in search.figure_calls] == ["покажи рис. 8"]
    assert evaluator.asked == ["t1"]
    assert reports[0].questions == 2
    assert reports[0].retrieval.figure_questions == 1 and reports[0].retrieval.answered == 1


def test_index_check_counts_figures_and_their_descriptions(tmp_path):
    import numpy as np

    from app.rag.evaluate.index_check import check_index, render_index_check
    from app.rag.types import Chunk, Figure

    manuals, source, store = _index_check_fixture(tmp_path)
    document_id = store._chunks[0].document_id
    figures = [
        Figure(1, tmp_path / "a.png", "Рис. 1 Насос", "Рис. 1 Насос"),
        Figure(2, tmp_path / "b.png", None, "Заголовок модуля. Текст под рисунком"),
        Figure(2, tmp_path / "c.png", None, ""),
    ]
    store.remove_document(document_id)
    store.add_document(
        [Chunk("text", document_id, 1, "", ("A",))],
        np.ones((1, 3), dtype=np.float32),
        figures=figures,
        figure_vectors=np.ones((3, 3), dtype=np.float32),
    )

    [check] = check_index(manuals, source, store)

    assert (check.figures, check.described) == (3, 2)
    assert "| Рисунков | С описанием |" in render_index_check([check])
    assert "| 3 | 67% (2) |" in render_index_check([check])
