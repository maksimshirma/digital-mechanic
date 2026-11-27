from collections import Counter
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.config.manuals import ManualsConfig
from app.config.paths import PROJECT_ROOT

DEFAULT_DATASET = PROJECT_ROOT / "backend" / "tests" / "rag_eval" / "questions.yaml"


class QuestionType(StrEnum):
    ANSWER = "answer"  # ответ есть в руководстве двигателя ТС
    TRAP = "trap"  # ответ только в руководстве другого двигателя
    NO_ANSWER = "no_answer"  # ответа нет ни в одном руководстве


class AnswerKind(StrEnum):
    NORM = "norm"  # норматив с числом
    PROCEDURE = "procedure"
    CAN_DRIVE = "can_drive"  # «можно ли ехать»


class Split(StrEnum):
    TUNE = "tune"  # подбор порога, k и нарезки
    CONTROL = "control"  # контроль: при настройке не используется


# Состав набора и разбивка на подбор / контроль: (с ответом, ловушки, без ответа)
COMPOSITION = {QuestionType.ANSWER: 90, QuestionType.TRAP: 30, QuestionType.NO_ANSWER: 30}
SPLIT_COMPOSITION = {
    Split.TUNE: {QuestionType.ANSWER: 63, QuestionType.TRAP: 21, QuestionType.NO_ANSWER: 21},
    Split.CONTROL: {QuestionType.ANSWER: 27, QuestionType.TRAP: 9, QuestionType.NO_ANSWER: 9},
}


class Question(BaseModel):
    """Вопрос набора: `doc` и `page` — эталон (у `no_answer` пусты)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    type: QuestionType
    kind: AnswerKind | None = None  # вид вопроса с ответом: норматив, процедура, «можно ли ехать»
    engine_model: str = Field(min_length=1)  # двигатель ТС, в сессии которого задан вопрос
    doc: str | None = None  # название документа, как в config/manuals.yaml
    page: int | None = Field(default=None, ge=1)  # страница PDF, с 1
    split: Split


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[Question]

    def by_split(self, split: str) -> list[Question]:
        """`tune`, `control` или `all`."""
        if split == "all":
            return list(self.questions)
        return [q for q in self.questions if q.split == Split(split)]


def load_dataset(path: Path = DEFAULT_DATASET) -> Dataset:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Dataset.model_validate(data or {"questions": []})


def manual_engines(manuals: ManualsConfig) -> dict[str, tuple[str, ...]]:
    """Название документа -> модели двигателей."""
    return {entry.title: tuple(entry.engine_models) for entry in manuals.manuals}


def validate_dataset(
    dataset: Dataset,
    documents: Mapping[str, tuple[str, ...]],
    page_counts: Mapping[str, int] | None = None,
) -> list[str]:
    """Ошибки набора строками; пусто — набор годен.

    `documents` — название документа -> двигатели, `page_counts` — название -> число страниц PDF
    (если не передано, существование страницы не проверяется).
    """
    errors: list[str] = []
    questions = dataset.questions
    for item, count in Counter(q.id for q in questions).items():
        if count > 1:
            errors.append(f"{item}: id повторяется")
    if len(questions) != sum(COMPOSITION.values()):
        errors.append(f"вопросов {len(questions)}, нужно {sum(COMPOSITION.values())}")
    counts = Counter(q.type for q in questions)
    for kind, need in COMPOSITION.items():
        if counts[kind] != need:
            errors.append(f"{kind.value}: {counts[kind]} вопросов, нужно {need}")
    by_split = Counter((q.split, q.type) for q in questions)
    for split, composition in SPLIT_COMPOSITION.items():
        for kind, need in composition.items():
            if by_split[(split, kind)] != need:
                errors.append(
                    f"{split.value}/{kind.value}: {by_split[(split, kind)]}, нужно {need}"
                )
    engines = {engine for models in documents.values() for engine in models}
    errors += _engine_balance(questions, engines)
    errors += [e for q in questions for e in _question_errors(q, documents, page_counts)]
    return errors


def _engine_balance(questions: list[Question], engines: set[str]) -> list[str]:
    """Вопросы с ответом поровну на двигатель и в обеих частях.

    Поровну — с разницей не больше 1: 90 на 4 двигателя не делится нацело.
    """
    answered = [q for q in questions if q.type == QuestionType.ANSWER]
    found = Counter(q.engine_model for q in answered)
    per_engine = {engine: found[engine] for engine in sorted(engines)}
    errors = []
    if per_engine and max(per_engine.values()) - min(per_engine.values()) > 1:
        errors.append(f"с ответом неравномерно по двигателям: {per_engine}")
    for split in Split:
        present = {q.engine_model for q in answered if q.split == split}
        for engine in sorted(engines - present):
            errors.append(f"{split.value}: нет вопросов с ответом для {engine}")
    return errors


def _question_errors(
    q: Question, documents: Mapping[str, tuple[str, ...]], page_counts: Mapping[str, int] | None
) -> list[str]:
    errors: list[str] = []
    if q.type == QuestionType.NO_ANSWER:
        if q.doc is not None or q.page is not None or q.kind is not None:
            errors.append(f"{q.id}: у вопроса без ответа doc, page и kind пусты")
        return errors
    if q.type == QuestionType.ANSWER and q.kind is None:
        errors.append(f"{q.id}: у вопроса с ответом нужен kind")
    if q.type == QuestionType.TRAP and q.kind is not None:
        errors.append(f"{q.id}: у ловушки kind пуст")
    if q.doc is None or q.page is None:
        return [*errors, f"{q.id}: нужны эталонные doc и page"]
    if q.doc not in documents:
        return [*errors, f"{q.id}: документа «{q.doc}» нет в манифесте"]
    own = q.engine_model in documents[q.doc]
    if q.type == QuestionType.ANSWER and not own:
        errors.append(f"{q.id}: «{q.doc}» не относится к двигателю {q.engine_model}")
    if q.type == QuestionType.TRAP and own:
        errors.append(f"{q.id}: ловушка должна ссылаться на руководство другого двигателя")
    if page_counts is not None and not 1 <= q.page <= page_counts.get(q.doc, 0):
        errors.append(f"{q.id}: страницы {q.page} нет в PDF «{q.doc}»")
    return errors


def pdf_page_counts(manuals: ManualsConfig, source_dir: Path) -> dict[str, int]:
    """Название документа -> число страниц PDF из папки руководств."""
    import pymupdf

    counts = {}
    for entry in manuals.manuals:
        with pymupdf.open(source_dir / entry.file) as pdf:
            counts[entry.title] = pdf.page_count
    return counts
