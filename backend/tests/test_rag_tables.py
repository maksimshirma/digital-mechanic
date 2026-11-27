from app.rag.chunking import chunk_pages
from app.rag.pages import Page
from app.rag.tables import Table, TableContext, find_title, has_header, table_texts

BBOX = (0.0, 100.0, 500.0, 300.0)


def table(rows, title=""):
    return Table(rows, BBOX, title)


def test_header_is_the_first_row_without_numbers():
    assert has_header([["Деталь", "Момент, Н·м"], ["Болт", "120"]])
    assert not has_header([["Болт", "120"], ["Гайка", "80"]])
    assert not has_header([])


def test_rows_are_written_with_the_header():
    rows = [["Соединение", "Момент, Н·м", "Ключ"], ["Болты головки", "100", "S=17"]]

    [text], context = table_texts(table(rows, "Таблица 1. Моменты затяжки"), None, 5)

    assert text == "Таблица 1. Моменты затяжки\nБолты головки — Момент, Н·м: 100; Ключ: S=17"
    assert context == TableContext(rows[0], "Таблица 1. Моменты затяжки", 3, 5)


def test_table_without_header_is_written_with_cells_in_a_row():
    [text], context = table_texts(table([["Болт", "120"], ["Гайка", "80"]]), None, 1)

    assert text == "Болт; 120\nГайка; 80" and context is None


def test_continuation_takes_the_header_and_title_from_the_previous_page():
    first = table([["Деталь", "Момент"], ["Болт", "120"]], "Таблица 2. Моменты")
    _, context = table_texts(first, None, 7)
    cont = table([["Гайка", "80"]])

    [text], new_context = table_texts(cont, context, 8)

    assert text == "Таблица 2. Моменты\nГайка — Момент: 80"
    assert new_context.page == 8 and new_context.header == ["Деталь", "Момент"]


def test_no_continuation_from_a_distant_page_or_with_other_columns():
    _, context = table_texts(table([["Деталь", "Момент"], ["Болт", "120"]], "Т"), None, 7)

    [far], _ = table_texts(table([["Гайка", "80"]]), context, 9)
    [wide], _ = table_texts(table([["Гайка", "80", "S=13"]]), context, 8)

    assert far == "Гайка; 80" and wide == "Гайка; 80; S=13"


def test_merged_first_cell_is_filled_from_the_row_above():
    rows = [["Узел", "Параметр", "Значение"], ["Головка", "Момент", "100"], ["", "Угол", "90"]]

    [text], _ = table_texts(table(rows), None, 1)

    assert text.splitlines() == [
        "Головка — Параметр: Момент; Значение: 100",
        "Головка — Параметр: Угол; Значение: 90",
    ]


def test_big_table_is_cut_into_groups_with_the_title_in_each():
    rows = [["Деталь", "Значение"]] + [[f"деталь{i}", f"w{i} " + "слово " * 18] for i in range(30)]

    texts, _ = table_texts(table(rows, "Таблица 3. Большая"), None, 1)

    assert len(texts) > 1
    assert all(t.startswith("Таблица 3. Большая\n") for t in texts)
    assert all(len(t.split()) <= 150 for t in texts)
    assert sum(t.count("деталь") for t in texts) == 30


def test_title_is_the_nearest_block_named_table_or_a_short_block_just_above():
    blocks = [
        ("Обычный абзац из длинного текста " * 5, (0, 10, 500, 40)),
        ("Таблица 1\nМоменты затяжки", (0, 60, 500, 90)),
        ("Подпись", (0, 92, 500, 98)),
    ]

    assert find_title(BBOX, blocks) == "Таблица 1 Моменты затяжки"
    assert find_title(BBOX, [("Короткий заголовок", (0, 80, 500, 95))]) == "Короткий заголовок"
    assert find_title(BBOX, [("Слово " * 30, (0, 80, 500, 95))]) == ""
    assert find_title(BBOX, [("Далеко", (0, 0, 500, 10))]) == ""


def test_chunk_pages_marks_table_chunks_and_uses_continuation_across_pages():
    first = Page(1, [], [table([["Деталь", "Момент"], ["Болт", "120"]], "Таблица 5")])
    second = Page(2, [], [table([["Гайка", "80"]])])

    chunks = chunk_pages([first, second], "doc", ("M",))

    assert [c.is_table for c in chunks] == [True, True]
    assert chunks[0].text == "Таблица 5\nБолт — Момент: 120"
    assert chunks[1].text == "Таблица 5\nГайка — Момент: 80" and chunks[1].page == 2
