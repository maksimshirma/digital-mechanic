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

    def search(self, engine_model, query):
        self.calls.append((engine_model, query))
        return self.by_question.get(query, [])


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
    assert "## tune (105 вопросов)" in text and "## control (45 вопросов)" in text
    assert "recall@3" in text
    assert (no_index.params.threshold, no_index.params.k) == (0.7, 3)


def test_command_takes_defaults_from_config_and_one_split(tmp_path, no_index):
    args = parse_args(["--output-dir", str(tmp_path), "--split", "control", "--retrieval-only"])

    text = run(args, search_factory=no_index)

    assert "## control (45 вопросов)" in text and "## tune" not in text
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

    assert [r.questions for r in reports] == [45]
    assert len(search.calls) == 45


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

    def factory(config, manuals, search, params, source_dir, output_dir, *, read_cache):
        seen["read_cache"] = read_cache
        return evaluator

    args = parse_args(["--output-dir", str(tmp_path), "--no-cache"])

    text = run(args, search_factory=no_index, evaluator_factory=factory)

    assert seen == {"read_cache": False}
    assert len(evaluator.asked) == 150
    assert text.count("correctness (вопросы с ответом) | 1.00 (63/63)") == 1
    assert text.count("correctness (вопросы с ответом) | 1.00 (27/27)") == 1
    assert text.count("refusal (ловушки и вопросы без ответа) | 1.00 (42/42)") == 1
    assert "ответы агента: да" in text


def test_command_reads_cache_by_default(tmp_path, no_index):
    seen = {}

    def factory(config, manuals, search, params, source_dir, output_dir, *, read_cache):
        seen["read_cache"] = read_cache
        return FakeEvaluator()

    run(parse_args(["--output-dir", str(tmp_path), "--split", "control"]), no_index, factory)

    assert seen == {"read_cache": True}


def test_retrieval_only_does_not_build_evaluator(tmp_path, no_index):
    def factory(*args, **kwargs):
        raise AssertionError("судья не нужен")

    text = run(parse_args(["--output-dir", str(tmp_path), "--retrieval-only"]), no_index, factory)

    assert "ответы агента: нет (--retrieval-only)" in text and "correctness" not in text
