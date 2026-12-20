"""Unit tests for PDF read-bundle helpers (FR-20, FR-24)."""

from __future__ import annotations

from doreader.pipeline.bundle import _inject_page_references


def test_inject_page_references_adds_table_and_image_links_inside_page_block():
    text = (
        "<!-- page: 1 -->\nIsi halaman satu.\n<!-- /page -->\n\n"
        "<!-- page: 2 -->\nIsi halaman dua.\n<!-- /page -->\n"
    )
    tables = [{"index": 1, "page": 1, "file": "table-001.csv"}]
    images = [
        {
            "index": 1,
            "file": "image-001.png",
            "pages": [2, 3],
        }
    ]
    result = _inject_page_references(text, tables=tables, images=images)
    page1_marker = result.index("<!-- page: 1 -->")
    page1_end = result.index("<!-- /page -->", page1_marker)
    page2_marker = result.index("<!-- page: 2 -->")
    page1 = result[page1_marker:page1_end]
    page2 = result[page2_marker:]
    assert "[Tabel 1 → tables/table-001.csv]" in page1
    assert "![Gambar 1: hal. 2](images/image-001.png)" in page2
    assert page1.index("[Tabel 1") < page1_end
    assert "table-001" not in page2
    # Content outside references stays intact.
    assert "Isi halaman satu." in page1
    assert "Isi halaman dua." in page2


def test_inject_page_references_leaves_unreferenced_pages_unchanged():
    text = "<!-- page: 1 -->\nHanya teks.\n<!-- /page -->\n"
    result = _inject_page_references(text, tables=[], images=[])
    assert result == text


def test_inject_page_references_handles_blank_page():
    text = "<!-- page: 1 -->\n<!-- /page -->\n"
    tables = [{"index": 2, "page": 1, "file": "table-002.csv"}]
    result = _inject_page_references(text, tables=tables, images=[])
    assert result == ("<!-- page: 1 -->\n[Tabel 2 → tables/table-002.csv]\n<!-- /page -->\n")


def test_inject_page_references_keeps_multiple_tables_in_order():
    text = "<!-- page: 3 -->\nTeks.\n<!-- /page -->\n"
    tables = [
        {"index": 1, "page": 3, "file": "table-001.csv"},
        {"index": 2, "page": 3, "file": "table-002.csv"},
    ]
    result = _inject_page_references(text, tables=tables, images=[])
    first = result.index("[Tabel 1 → tables/table-001.csv]")
    second = result.index("[Tabel 2 → tables/table-002.csv]")
    assert first < second
