"""Unit tests for PDF table helpers (FR-20, FR-21)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from doreader.pdf.tables import (
    ExtractedTable,
    _detect_merged_cells,
    clean_cell,
    render_csv,
    render_table_markdown,
    render_tables_markdown,
    table_filename,
    write_tables,
)


def _table(index: int = 1) -> ExtractedTable:
    return ExtractedTable(
        index=index,
        page=index,
        rows=2,
        cols=2,
        bbox=(10.0, 20.0, 110.0, 60.0),
        cells=[["Nama", "Nilai"], ["A|B", "10"]],
    )


def test_clean_cell_normalises_none_whitespace_and_unicode():
    assert clean_cell(None) == ""
    assert clean_cell("  a\n\t b  ") == "a b"
    assert clean_cell("\ufb01le\u00a0x") == "file x"
    assert clean_cell(123) == "123"


def test_table_filename_and_markdown_escaping():
    assert table_filename(1) == "table-001.csv"
    assert table_filename(12) == "table-012.csv"
    table = _table()
    md = render_table_markdown(table)
    assert "### Tabel 1 (hal. 1) — 2x2" in md
    assert "| Nama | Nilai |" in md
    assert "| A\\|B | 10 |" in md


def test_render_csv_uses_lf_and_quotes_when_needed():
    table = ExtractedTable(
        index=1,
        page=1,
        rows=2,
        cols=2,
        bbox=(0.0, 0.0, 1.0, 1.0),
        cells=[["a", "b,c"], ['say "hi"', "d"]],
    )
    csv_text = render_csv(table)
    assert "\r" not in csv_text
    assert csv_text == 'a,"b,c"\n"say ""hi""",d\n'


def test_render_tables_markdown_no_tables_message():
    text = render_tables_markdown([])
    assert "Tidak ada tabel" in text


def test_detect_merged_cells_from_geometry():
    # 2x2 grid with the top row spanning both columns.
    fake = SimpleNamespace(
        cells=[
            (0.0, 0.0, 20.0, 10.0),
            (0.0, 10.0, 10.0, 20.0),
            (10.0, 10.0, 20.0, 20.0),
        ]
    )
    grid = [["AB", ""], ["C", "D"]]
    merged, warnings = _detect_merged_cells(fake, grid=grid)
    assert warnings == []
    assert merged == [{"row": 0, "col": 0, "rowspan": 1, "colspan": 2, "value": "AB"}]


def test_detect_merged_cells_flags_unaligned_geometry():
    fake = SimpleNamespace(cells=[(0.0, 0.0, 10.0, 10.0), (10.0, 10.0, 10.0, 20.0)])
    merged, warnings = _detect_merged_cells(fake, grid=[["A", "B"], ["C", "D"]])
    assert any("tidak sejajar" in warning for warning in warnings)
    assert isinstance(merged, list)


def test_write_tables_writes_metadata_and_removes_stale_csv(tmp_path: Path):
    tables_dir = tmp_path / "tables"
    tables_dir.mkdir()
    stale = tables_dir / "table-009.csv"
    stale.write_text("stale\n", encoding="utf-8")
    table = _table()
    written = write_tables(tables_dir, [table], pages=[1], page_count=3)
    assert not stale.exists()
    assert written.tables_json == (tables_dir / "tables.json").resolve()
    assert written.csv_paths == [(tables_dir / "table-001.csv").resolve()]
    payload = json.loads(written.tables_json.read_text(encoding="utf-8"))
    assert payload["count"] == 1
    assert payload["pages_total"] == 3
    assert payload["pages"] == [1]
    entry = payload["tables"][0]
    assert entry["index"] == 1
    assert entry["page"] == 1
    assert entry["rows"] == 2 and entry["cols"] == 2
    assert entry["bbox"] == [10.0, 20.0, 110.0, 60.0]
    assert entry["file"] == "table-001.csv"
    assert entry["path"] == str((tables_dir / "table-001.csv").resolve())
    assert entry["merged"] is False
    assert entry["merged_cells"] == []
    assert written.csv_paths[0].read_text(encoding="utf-8") == "Nama,Nilai\nA|B,10\n"


def test_write_tables_empty_clears_old_tables(tmp_path: Path):
    tables_dir = tmp_path / "tables"
    tables_dir.mkdir()
    (tables_dir / "table-001.csv").write_text("x\n", encoding="utf-8")
    written = write_tables(tables_dir, [], pages=[1], page_count=1)
    assert not (tables_dir / "table-001.csv").exists()
    payload = json.loads(written.tables_json.read_text(encoding="utf-8"))
    assert payload["count"] == 0
    assert payload["tables"] == []
