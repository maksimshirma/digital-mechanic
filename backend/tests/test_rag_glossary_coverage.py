from pathlib import Path

import pymupdf
import pytest
import yaml

from app.config.glossary import GlossaryConfig
from app.config.manuals import ManualsConfig
from app.config.paths import PROJECT_ROOT, from_root
from app.config.settings import Settings
from app.rag.evaluate.glossary_coverage import (
    Candidate,
    collect,
    coverage,
    known_names,
    missing,
    render_coverage,
)

TEXT = (
    "ГБЦ ГБЦ ГБЦ затяжка. ТНВД ТНВД ТНВД. МАСЛО МАСЛО МАСЛО и масло и масло. "
    "Момент 120 Н·м, 12 кгс·м, 14 кгс·м, 15 кгс·м, 100 кПа, 1 кПа, 2 кПа."
)


def test_collect_finds_abbreviations_and_units_but_not_capitalised_words():
    abbreviations, units = collect([TEXT])

    assert abbreviations["ГБЦ"] == 3 and abbreviations["ТНВД"] == 3
    assert "МАСЛО" not in abbreviations  # то же слово встречается строчным
    assert units["кгс·м"] == 3 and units["кПа"] == 3 and units["Н·м"] == 1


def _pdf(tmp_path, text):
    path = tmp_path / "a.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_textbox(pymupdf.Rect(40, 40, 550, 800), text, fontsize=10)
    pdf.save(path)
    pdf.close()
    return tmp_path


def test_coverage_marks_what_the_glossary_knows_and_reports_the_missing(tmp_path):
    source = _pdf(tmp_path, "GBC GBC GBC GBC GBC ABS ABS ABS ABS ABS KPA KPA KPA")
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": "a.pdf", "title": "A", "engine_models": ["M"]}]}
    )
    config = GlossaryConfig(terms={"GBC": ["head"]})

    candidates = coverage(manuals, source, config)

    by_name = {c.name: c for c in candidates}
    assert by_name["GBC"].covered and not by_name["ABS"].covered
    assert [c.name for c in missing(candidates)] == ["ABS"]


def test_known_names_include_terms_forms_units_and_ignored():
    config = GlossaryConfig(
        terms={"ГБЦ": ["Головка цилиндров"]}, units=[["кПа", "МПа"]], ignore=["ГОСТ"]
    )

    assert known_names(config) == {"гбц", "головка цилиндров", "кпа", "мпа", "гост"}


def test_render_marks_uncovered_with_a_high_count():
    text = render_coverage(
        [
            Candidate("ГБЦ", 9, True, False),
            Candidate("АБВ", 7, False, False),
            Candidate("ГД", 3, False, False),
        ]
    )

    assert "не покрыто с частотой ≥ 5: 1" in text
    assert "| АБВ | сокращение | 7 | **нет** |" in text and "| ГД | сокращение | 3 | нет |" in text


def test_shipped_glossary_covers_every_candidate_of_the_starter_manuals():
    config = yaml.safe_load((PROJECT_ROOT / "config" / "glossary.yaml").read_text(encoding="utf-8"))
    manuals = ManualsConfig.model_validate(
        yaml.safe_load((PROJECT_ROOT / "config" / "manuals.yaml").read_text(encoding="utf-8"))
    )
    source = Path(from_root(Settings().manuals_source_dir))
    if not all((source / entry.file).is_file() for entry in manuals.manuals):
        pytest.skip("нет PDF руководств в MANUALS_SOURCE_DIR")

    candidates = coverage(manuals, source, GlossaryConfig.model_validate(config))

    assert missing(candidates) == []
