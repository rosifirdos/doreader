"""Unit tests for PDF text ordering, block grouping and truncation planning (FR-11, FR-18)."""

from __future__ import annotations

from doreader.pdf.text import (
    TEXT_MODES,
    TextBlock,
    TextLine,
    TextSpan,
    _truncation_plan,
    group_lines,
    order_lines,
    render_blocks,
)


def _line(text: str, x0: float, y0: float, x1: float, *, size: float = 12.0) -> TextLine:
    span = TextSpan(text=text, x0=x0, y0=y0, x1=x1, y1=y0 + size, size=size)
    return TextLine(spans=(span,), x0=x0, y0=y0, x1=x1, y1=y0 + size)


def _texts(lines: list[TextLine]) -> list[str]:
    return [line.raw_text for line in lines]


def test_text_modes_constant():
    assert TEXT_MODES == ("plain", "blocks", "layout")


def test_single_column_is_sorted_top_to_bottom():
    lines = [
        _line("baris 3", 72, 200, 400),
        _line("baris 1", 72, 100, 400),
        _line("baris 2", 72, 150, 400),
    ]
    ordered = order_lines(lines, 595)
    assert _texts(ordered) == ["baris 1", "baris 2", "baris 3"]


def test_two_columns_are_read_column_by_column_not_row_by_row():
    lines = [
        _line("KIRI-1", 72, 100, 280),
        _line("KANAN-1", 320, 100, 520),
        _line("KIRI-2", 72, 130, 280),
        _line("KANAN-2", 320, 130, 520),
    ]
    ordered = order_lines(lines, 595)
    assert _texts(ordered) == ["KIRI-1", "KIRI-2", "KANAN-1", "KANAN-2"]


def test_header_and_footer_stay_outside_columns():
    lines = [
        _line("HEADER", 72, 40, 520),
        _line("KIRI-1", 72, 100, 280),
        _line("KANAN-1", 320, 100, 520),
        _line("KIRI-2", 72, 130, 280),
        _line("KANAN-2", 320, 130, 520),
        _line("FOOTER", 72, 800, 520),
    ]
    ordered = order_lines(lines, 595)
    assert _texts(ordered) == [
        "HEADER",
        "KIRI-1",
        "KIRI-2",
        "KANAN-1",
        "KANAN-2",
        "FOOTER",
    ]


def test_lines_in_same_column_and_row_are_ordered_left_to_right():
    lines = [
        _line("kanan", 200, 100, 300),
        _line("kiri", 72, 100, 150),
    ]
    ordered = order_lines(lines, 595)
    assert _texts(ordered) == ["kiri", "kanan"]


def test_order_lines_handles_empty_and_single():
    assert order_lines([], 595) == []
    single = _line("satu", 72, 100, 150)
    assert order_lines([single], 595) == [single]


def test_group_lines_merges_consecutive_wrapped_lines():
    lines = [
        _line("Baris pertama", 72, 100, 400),
        _line("lanjutan baris", 72, 116, 400),
    ]
    blocks = group_lines(lines)
    assert len(blocks) == 1
    assert len(blocks[0].lines) == 2


def test_group_lines_starts_new_block_on_vertical_gap_or_indent():
    lines = [
        _line("Paragraf satu", 72, 100, 400),
        _line("masih satu", 72, 116, 400),
        _line("Paragraf dua", 72, 200, 400),
        _line("Paragraf tiga", 90, 220, 400),
    ]
    blocks = group_lines(lines)
    assert len(blocks) == 3
    assert [len(block.lines) for block in blocks] == [2, 1, 1]


def test_render_modes_differ_in_line_handling():
    first = _line("Baris satu", 72, 100, 200)
    second = _line("baris dua", 72, 116, 200)
    block = TextBlock(lines=(first, second))

    plain = render_blocks([block], "plain")
    assert plain == "Baris satu baris dua"

    blocks = render_blocks([block], "blocks")
    assert blocks == "Baris satu\nbaris dua"

    layout = render_blocks([block], "layout")
    assert layout == "Baris satu\nbaris dua"


def test_render_blocks_separates_paragraphs_with_blank_line():
    block1 = TextBlock(lines=(_line("Satu", 72, 100, 200),))
    block2 = TextBlock(lines=(_line("Dua", 72, 200, 200),))
    assert render_blocks([block1, block2], "plain") == "Satu\n\nDua"


def test_render_layout_reproduces_span_gaps():
    left = TextSpan(text="Nama", x0=72, y0=100, x1=100, y1=112, size=12)
    right = TextSpan(text="Nilai", x0=180, y0=100, x1=220, y1=112, size=12)
    line = TextLine(spans=(left, right), x0=72, y0=100, x1=220, y1=112)
    layout = render_blocks([TextBlock(lines=(line,))], "layout")
    assert layout.startswith("Nama")
    assert layout.endswith("Nilai")
    assert len(layout) > len("Nama Nilai")


def test_truncation_plan_points_to_remaining_pages():
    full = (
        "<!-- page: 1 -->\nisi satu\n<!-- /page -->\n\n"
        "<!-- page: 2 -->\nisi dua\n<!-- /page -->\n\n"
        "<!-- page: 3 -->\nisi tiga\n<!-- /page -->"
    )
    cut = full.index("<!-- page: 2 -->") + 5
    hint, next_steps = _truncation_plan(
        full, max_chars=cut, path="doc.pdf", selected_pages=[1, 2, 3]
    )
    assert "--pages 2-3" in hint
    assert next_steps == ['doreader text "doc.pdf" --pages 2-3 --max-chars ' + str(cut)]


def test_truncation_plan_includes_partially_rendered_page():
    full = (
        "<!-- page: 1 -->\nisi satu\n<!-- /page -->\n\n"
        "<!-- page: 2 -->\nisi dua\n<!-- /page -->"
    )
    cut = full.index("isi dua") + 2
    hint, next_steps = _truncation_plan(
        full, max_chars=cut, path="doc.pdf", selected_pages=[1, 2]
    )
    assert "--pages 2" in next_steps[0]
    assert "--pages 2," not in next_steps[0]


def test_truncation_plan_falls_back_to_larger_limit_for_last_page():
    # No page marker survived inside the limit: resume from the last selected page.
    full = "x" * 500
    hint, next_steps = _truncation_plan(
        full, max_chars=100, path="doc.pdf", selected_pages=[1]
    )
    assert "Naikkan --max-chars" in hint
    assert "--max-chars 200" in next_steps[0]
