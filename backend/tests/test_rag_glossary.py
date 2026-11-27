import numpy as np
import pytest
import yaml
from pydantic import ValidationError

from app.config.glossary import GlossaryConfig
from app.config.paths import PROJECT_ROOT
from app.rag.glossary import Glossary, normalize_for_words
from app.rag.store import NumpyBm25Store
from app.rag.types import Chunk


def glossary(terms=None, units=None) -> Glossary:
    return Glossary(GlossaryConfig(terms=terms or {}, units=units or []))


def test_abbreviation_expands_to_full_names_and_back():
    g = glossary({"ГБЦ": ["головка блока цилиндров"]})

    assert g.expand("момент затяжки ГБЦ") == "момент затяжки ГБЦ головка блока цилиндров"
    assert g.expand("болты головка блока цилиндров") == "болты головка блока цилиндров ГБЦ"
    assert g.expand("момент затяжки") == "момент затяжки"


def test_abbreviation_is_case_sensitive_but_full_names_are_not():
    g = glossary({"ТО": ["техническое обслуживание"]})

    assert g.expand("а то и это") == "а то и это"
    assert g.expand("Техническое Обслуживание") == "Техническое Обслуживание ТО"


def test_units_group_adds_the_neighbours():
    g = glossary(units=[["кгс/см²", "кПа", "МПа"]])

    assert g.expand("давление масла кПа") == "давление масла кПа кгс/см² МПа"


def test_already_present_forms_are_not_repeated():
    g = glossary({"ОЖ": ["охлаждающая жидкость", "антифриз"]})

    assert g.expand("ОЖ и антифриз") == "ОЖ и антифриз охлаждающая жидкость"


def test_normalization_keeps_units_and_numbers_as_tokens():
    assert normalize_for_words("момент 120 Н·м и 12 кгс·м") == "момент 120 нм и 12 кгсм"
    assert normalize_for_words("Н∙м, Н м, Нм") == "нм, нм, нм"
    assert normalize_for_words("зазор 0,25 мм и 0.30") == "зазор 0_25 мм и 0_30"
    assert normalize_for_words("240-260 и 240…260 и 3 – 4") == "240 260 и 240 260 и 3 4"
    assert normalize_for_words("давление 4 кгс/см²") == "давление 4 кгссм2"
    assert normalize_for_words("Нм") == "нм"
    assert normalize_for_words("Новый метр") == "Новый метр"  # «Н» внутри слова не единица


def _store(tmp_path, texts):
    store = NumpyBm25Store(tmp_path)
    chunks = [Chunk(t, "d", i + 1, "", ("M",)) for i, t in enumerate(texts)]
    store.add_document(chunks, np.ones((len(texts), 3), dtype=np.float32))
    return store


def test_words_search_matches_unit_spellings_and_decimals(tmp_path):
    store = _store(tmp_path, ["момент затяжки 120 Н·м", "зазор 0,25 мм", "давление масла"])

    assert store.search_words("момент 120 Нм", 3)[0].chunk.page == 1
    assert store.search_words("момент 120 Н∙м", 3)[0].chunk.page == 1
    assert store.search_words("зазор 0,25", 3)[0].chunk.page == 2


def test_interval_numbers_are_searchable_separately(tmp_path):
    store = _store(tmp_path, ["момент 240-260 Н·м", "момент 100 Н·м"])

    hits = store.search_words("260", 3)

    assert [h.chunk.page for h in hits] == [1]


def test_query_with_abbreviation_finds_the_full_name(tmp_path):
    store = _store(tmp_path, ["болты головки блока цилиндров", "болты шатуна"])
    g = glossary({"ГБЦ": ["головка блока цилиндров"]})

    hits = store.search_words(g.expand("болты ГБЦ"), 3)

    assert hits[0].chunk.page == 1


def test_glossary_file_is_valid_and_has_the_core_abbreviations():
    data = yaml.safe_load((PROJECT_ROOT / "config" / "glossary.yaml").read_text(encoding="utf-8"))

    config = GlossaryConfig.model_validate(data)

    assert {"ГБЦ", "ОЖ", "ТНВД", "ГРМ"} <= set(config.terms)
    assert any("Н·м" in group and "кгс·м" in group for group in config.units)


def test_glossary_schema_rejects_empty_forms_and_short_unit_groups():
    with pytest.raises(ValidationError):
        GlossaryConfig(terms={"ГБЦ": []})
    with pytest.raises(ValidationError):
        GlossaryConfig(units=[["кПа"]])
