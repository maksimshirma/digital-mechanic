from dataclasses import dataclass
from datetime import datetime

from app.rag.evaluate.answer_metrics import AnswerMetrics
from app.rag.evaluate.retrieval import RetrievalMetrics


@dataclass(frozen=True)
class SplitReport:
    """Результаты прогона на одной части набора (`tune` или `control`)."""

    split: str
    questions: int
    retrieval: RetrievalMetrics
    answers: AnswerMetrics | None = None


def _ratio(done: int, total: int) -> str:
    return f"{done / total:.2f} ({done}/{total})" if total else "—"


def render_report(reports: list[SplitReport], params: dict[str, str], when: datetime) -> str:
    """Markdown-отчёт: он же печатается в консоль и пишется в файл."""
    lines = [f"# Отчёт по поиску {when:%Y-%m-%d %H:%M:%S}", ""]
    lines += [f"- {name}: {value}" for name, value in params.items()]
    for report in reports:
        m = report.retrieval
        lines += [
            "",
            f"## {report.split} ({report.questions} вопросов)",
            "",
            "| Метрика | Значение |",
            "|---|---|",
            f"| recall@{m.k} (вопросы с ответом) | {_ratio(m.hits, m.answered)} |",
            *(
                [
                    "| рисунок с эталонной страницы среди показанных "
                    f"| {_ratio(m.figure_hits, m.figure_questions)} |"
                ]
                if m.figure_questions
                else []
            ),
            *(
                [
                    f"| recall@{m.k} на табличных вопросах "
                    f"| {_ratio(m.table_hits, m.table_answered)} |"
                ]
                if m.table_answered
                else []
            ),
            f"| пустая выдача на ловушках | {_ratio(m.traps_empty, m.traps)} |",
            f"| пустая выдача на вопросах без ответа | {_ratio(m.no_answer_empty, m.no_answer)} |",
            f"| фрагменты чужого двигателя | {m.foreign_passages} |",
        ]
        if report.answers is not None:
            lines += _answer_rows(report.answers)
    return "\n".join(lines) + "\n"


def _answer_rows(a: AnswerMetrics) -> list[str]:
    rows = [
        f"| correctness (вопросы с ответом) | {_ratio(a.correct, a.answerable)} |",
        f"| faithfulness (все ответы) | {_ratio(a.faithful, a.judged)} |",
        f"| refusal (ловушки и вопросы без ответа) | {_ratio(a.refused, a.must_refuse)} |",
        f"| ложные отказы (на вопросах с ответом) | {_ratio(a.false_refusals, a.answerable)} |",
        f"| ссылки на руководство чужого двигателя | {a.foreign_references} |",
        *(
            [
                "| ответ по запрошенному руководству | "
                f"{_ratio(a.document_used, a.document_questions)} |"
            ]
            if a.document_questions
            else []
        ),
        f"| сбои агента или судьи | {a.errors} из {a.questions} |",
        f"| токены агента (вход / выход) | {a.prompt_tokens} / {a.completion_tokens} |",
    ]
    return rows
