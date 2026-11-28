import pytest

from app.config.manuals import ManualsConfig
from app.rag.evaluate.dataset import (
    DEFAULT_DATASET,
    Dataset,
    Question,
    load_dataset,
    manual_engines,
    validate_dataset,
)

DOCS = {"A РЭ": ("A",), "B РЭ": ("B",), "C РК": ("C1", "C2")}  # как ЗМЗ-40904/40905: один на два
ENGINES = ["A", "B", "C1", "C2"]
FOREIGN = {"A": "B РЭ", "B": "A РЭ", "C1": "A РЭ", "C2": "A РЭ"}
OWN = {"A": "A РЭ", "B": "B РЭ", "C1": "C РК", "C2": "C РК"}
PAGES = {"A РЭ": 50, "B РЭ": 50, "C РК": 50}
KINDS = ["norm", "procedure", "can_drive"]


def build() -> list[dict]:
    """150 допустимых вопросов: 90 / 30 / 30, 63+21+21 в tune и 27+9+9 в control."""
    items = []
    plan = {"answer": (63, 27), "trap": (21, 9), "no_answer": (21, 9)}
    for kind, (tune, control) in plan.items():
        for split, count in (("tune", tune), ("control", control)):
            for i in range(count):
                engine = ENGINES[len(items) % 4]
                item = {
                    "id": f"q{len(items)}",
                    "question": f"вопрос {len(items)}",
                    "type": kind,
                    "engine_model": engine,
                    "split": split,
                }
                if kind == "answer":
                    item |= {"kind": KINDS[i % 3], "doc": OWN[engine], "page": 1 + i % 50}
                if kind == "trap":
                    item |= {"doc": FOREIGN[engine], "page": 1 + i % 50}
                items.append(item)
    return items


def check(items, pages=PAGES) -> list[str]:
    return validate_dataset(Dataset(questions=[Question(**i) for i in items]), DOCS, pages)


def test_valid_dataset_passes():
    assert check(build()) == []


def test_wrong_total_and_composition_are_reported():
    errors = check(build()[:-1])

    assert any("вопросов 149" in e for e in errors)
    assert any("no_answer: 29" in e for e in errors)


def test_wrong_split_counts_are_reported():
    items = build()
    items[0]["split"] = "control"  # tune/answer -> control

    errors = check(items)

    assert any("tune/answer: 62" in e for e in errors)
    assert any("control/answer: 28" in e for e in errors)


def test_doc_and_page_must_be_empty_only_for_no_answer():
    items = build()
    no_answer = next(i for i in items if i["type"] == "no_answer")
    no_answer |= {"doc": "A РЭ", "page": 3}
    answer = next(i for i in items if i["type"] == "answer")
    del answer["doc"], answer["page"]

    errors = check(items)

    assert any(f"{no_answer['id']}: у вопроса без ответа" in e for e in errors)
    assert any(f"{answer['id']}: нужны эталонные doc и page" in e for e in errors)


def test_page_must_exist_in_pdf():
    items = build()
    answer = next(i for i in items if i["type"] == "answer")
    answer["page"] = 51

    assert any(f"{answer['id']}: страницы 51 нет в PDF" in e for e in check(items))


def test_answer_must_come_from_own_engine_and_trap_from_foreign():
    items = build()
    answer = next(i for i in items if i["type"] == "answer")
    answer["doc"] = FOREIGN[answer["engine_model"]]
    trap = next(i for i in items if i["type"] == "trap")
    trap["doc"] = OWN[trap["engine_model"]]

    errors = check(items)

    assert any(f"{answer['id']}: «{answer['doc']}» не относится" in e for e in errors)
    assert any(f"{trap['id']}: ловушка должна ссылаться" in e for e in errors)


def test_unknown_document_and_duplicate_ids_are_reported():
    items = build()
    items[0]["doc"] = "Нет такого"
    items[1]["id"] = items[0]["id"]

    errors = check(items)

    assert any("документа «Нет такого» нет в манифесте" in e for e in errors)
    assert any("id повторяется" in e for e in errors)


def test_answers_must_be_even_across_engines_and_present_in_both_splits():
    items = build()
    for item in items:
        if item["type"] == "answer" and item["engine_model"] == "C2":
            item |= {"engine_model": "A", "doc": OWN["A"]}

    errors = check(items)

    assert any("неравномерно по двигателям" in e for e in errors)
    assert any("нет вопросов с ответом для C2" in e for e in errors)


def test_answer_needs_kind():
    items = build()
    answer = next(i for i in items if i["type"] == "answer")
    del answer["kind"]

    assert any(f"{answer['id']}: у вопроса с ответом нужен kind" in e for e in check(items))


def test_page_check_is_skipped_without_page_counts():
    items = build()
    next(i for i in items if i["type"] == "answer")["page"] = 9999

    assert check(items, pages=None) == []


def test_split_selection_by_name():
    dataset = Dataset(questions=[Question(**i) for i in build()])

    assert (len(dataset.by_split("tune")), len(dataset.by_split("control"))) == (105, 45)
    assert len(dataset.by_split("all")) == 150
    with pytest.raises(ValueError):
        dataset.by_split("bad")


def test_default_dataset_file_loads():
    assert DEFAULT_DATASET.is_file()
    assert isinstance(load_dataset(), Dataset)


def test_manual_engines_come_from_manifest():
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": "a.pdf", "title": "A РЭ", "engine_models": ["A", "B"]}]}
    )

    assert manual_engines(manuals) == {"A РЭ": ("A", "B")}


def _manifest() -> ManualsConfig:
    import yaml

    from app.config.paths import PROJECT_ROOT

    path = PROJECT_ROOT / "config" / "manuals.yaml"
    return ManualsConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def test_shipped_dataset_is_valid_against_manifest():
    errors = validate_dataset(load_dataset(), manual_engines(_manifest()))

    assert errors == []


def test_shipped_dataset_pages_exist_in_pdfs():
    from app.config.paths import from_root
    from app.config.settings import Settings
    from app.rag.evaluate.dataset import pdf_page_counts

    source = from_root(Settings().manuals_source_dir)
    manifest = _manifest()
    if not all((source / entry.file).is_file() for entry in manifest.manuals):
        pytest.skip("нет PDF руководств в MANUALS_SOURCE_DIR")

    assert (
        validate_dataset(
            load_dataset(), manual_engines(manifest), pdf_page_counts(manifest, source)
        )
        == []
    )


def _extras(table=30, document=15, abbreviation=8, control=None):
    """Вопросы с метками; `control` — сколько из каждой метки в контроле."""
    items = []
    for tag, count in (("table", table), ("document", document), ("abbreviation", abbreviation)):
        ctrl = round(0.3 * count) if control is None else control
        for i in range(count):
            engine = ENGINES[i % 4]
            items.append(
                {
                    "id": f"x-{tag}-{i}",
                    "question": "вопрос",
                    "type": "answer",
                    "kind": "norm",
                    "engine_model": engine,
                    "doc": OWN[engine],
                    "page": 1 + i,
                    "split": "control" if i < ctrl else "tune",
                    "tags": [tag],
                }
            )
    return items


def test_questions_with_tags_extend_the_base_set_without_breaking_its_composition():
    assert check(build() + _extras()) == []


def test_tagged_counts_are_checked_per_tag():
    errors = check(build() + _extras(table=29, document=15, abbreviation=11))

    assert any("метка table: 29 вопросов, нужно 30" in e for e in errors)
    assert any("метка abbreviation: 11 вопросов, нужно 5–10" in e for e in errors)


def test_tagged_control_share_is_about_30_percent():
    errors = check(build() + _extras(control=0))

    assert any("метка table: в контроле 0 из 30" in e for e in errors)


def test_tagged_question_must_have_an_answer():
    extras = _extras()
    extras[0] |= {"type": "no_answer", "doc": None, "page": None, "kind": None}

    assert any(
        "x-table-0: вопрос с меткой должен быть с ответом" in e for e in check(build() + extras)
    )


def test_alt_reference_is_checked_like_the_main_one():
    items = build()
    answer = next(i for i in items if i["type"] == "answer" and i["engine_model"] == "C1")
    answer["alt"] = [{"doc": "C РК", "page": 5}]
    assert check(items) == []

    answer["alt"] = [
        {"doc": "A РЭ", "page": 5},
        {"doc": "C РК", "page": 99},
        {"doc": "Нет", "page": 1},
    ]
    errors = check(items)

    assert any("alt — «A РЭ» не относится к двигателю C1" in e for e in errors)
    assert any("alt — страницы 99 нет в PDF «C РК»" in e for e in errors)
    assert any("alt — документа «Нет» нет в манифесте" in e for e in errors)


def test_alt_only_for_questions_with_an_answer():
    items = build()
    trap = next(i for i in items if i["type"] == "trap")
    trap["alt"] = [{"doc": trap["doc"], "page": 2}]

    assert any("запасные эталоны alt только у вопроса с ответом" in e for e in check(items))


def test_references_list_main_and_alt():
    q = Question(**build()[0] | {"alt": [{"doc": "B РЭ", "page": 3}]})

    assert q.references == [(q.doc, q.page), ("B РЭ", 3)]


def _figure_questions(per_document=4, control=None):
    """Вопросы «покажи рисунок»: по `per_document` на каждое руководство DOCS."""
    items = []
    for doc, engines in DOCS.items():
        for i in range(per_document):
            items.append(
                {
                    "id": f"x-f-{doc[:1]}{i}",
                    "question": "Покажи рисунок",
                    "type": "answer",
                    "kind": "procedure",
                    "engine_model": engines[0],
                    "doc": doc,
                    "page": 1 + i,
                    "split": "tune",
                    "tags": ["figure"],
                }
            )
    ctrl = round(0.3 * len(items)) if control is None else control
    for item in items[:ctrl]:
        item["split"] = "control"
    return items


@pytest.fixture
def twelve_figure_questions(monkeypatch):
    # в тестовых DOCS три руководства: 3 × 4 вопроса вместо 5 × 4 боевых
    monkeypatch.setattr("app.rag.evaluate.dataset.FIGURE_QUESTIONS", 12)


def test_figure_questions_extend_the_set_four_per_manual(twelve_figure_questions):
    assert check(build() + _extras() + _figure_questions()) == []


def test_without_figure_questions_the_set_is_still_valid():
    assert check(build()) == []


def test_figure_questions_count_and_balance_are_checked(twelve_figure_questions):
    errors = check(build() + _extras() + _figure_questions(per_document=3))

    assert any("метка figure: 9 вопросов, нужно 12" in e for e in errors)
    assert any("«A РЭ» — 3 вопросов, нужно 4" in e for e in errors)


def test_figure_questions_need_the_30_percent_control_share(twelve_figure_questions):
    errors = check(build() + _extras() + _figure_questions(control=0))

    assert any("метка figure: в контроле 0 из 12" in e for e in errors)


def test_figure_question_must_have_an_answer_page(twelve_figure_questions):
    items = _figure_questions()
    items[0] |= {"type": "no_answer", "doc": None, "page": None, "kind": None}

    errors = check(build() + _extras() + items)

    assert any(f"{items[0]['id']}: вопрос с меткой должен быть с ответом" in e for e in errors)


def test_figure_tag_is_known_to_the_question_model():
    q = Question(**build()[0] | {"tags": ["figure"]})

    assert q.tags == ["figure"] and q.references == [(q.doc, q.page)]
