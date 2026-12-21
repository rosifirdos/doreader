"""DOCX table extraction: logical grid, merged cells, header rows, anchors, nested tables."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..pdf.common import with_markdown_notices
from ..pdf.tables import clean_cell, render_csv
from ..result import CommandOutput, UsageError
from ..util.paths import default_out_dir
from ..util.slug import slugify
from .body import split_sections
from .common import (
    OpenedDocx,
    is_element,
    open_docx,
    wattr,
    wtag,
)

TABLE_META_FILENAME = "tables.json"
_CONTAINER_TAGS = {wtag("sdt"), wtag("sdtContent"), wtag("customXml")}


def table_filename(index: int) -> str:
    return f"table-{index:03d}.csv"


def _int_value(raw: str | None, default: int) -> int:
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _is_on(node: Any | None) -> bool:
    if node is None:
        return False
    val = (wattr(node, "val") or "").lower()
    return val not in ("0", "false", "off")


def _iter_direct_table_items(container: Any) -> list[Any]:
    """Flatten sdt/customXml wrappers inside a table/row/cell container."""

    items: list[Any] = []
    for child in container:
        if not is_element(child):
            continue
        tag = child.tag
        if tag in (wtag("tbl"), wtag("tr"), wtag("tc"), wtag("p")):
            items.append(child)
        elif tag in _CONTAINER_TAGS:
            items.extend(_iter_direct_table_items(child))
    return items


def _paragraph_plain_text(paragraph: Any, tracked_changes: str = "final") -> str:
    """Plain text for one table-cell paragraph."""

    parts: list[str] = []

    def walk(node: Any) -> None:
        for child in node:
            if not is_element(child):
                continue
            tag = child.tag
            if tag in (wtag("pPr"), wtag("rPr")):
                continue
            if tag in (wtag("del"), wtag("moveFrom")):
                if tracked_changes == "all":
                    parts.append("{-")
                    walk(child)
                    parts.append("-}")
                continue
            if tag in (wtag("ins"), wtag("moveTo")):
                if tracked_changes == "all":
                    parts.append("{+")
                    walk(child)
                    parts.append("+}")
                else:
                    walk(child)
                continue
            if tag in (wtag("t"), wtag("delText")):
                parts.append(child.text or "")
            elif tag == wtag("tab"):
                parts.append(" ")
            elif tag in (wtag("br"), wtag("cr")):
                parts.append(" ")
            elif tag == wtag("noBreakHyphen"):
                parts.append("-")
            elif tag in (
                wtag("r"),
                wtag("hyperlink"),
                wtag("smartTag"),
                wtag("sdt"),
                wtag("sdtContent"),
                wtag("customXml"),
                wtag("fldSimple"),
            ):
                walk(child)

    walk(paragraph)
    return "".join(parts)


def _cell_direct_parts(cell: Any, tracked_changes: str) -> tuple[list[str], list[Any]]:
    """Return ``(paragraph_texts, nested_tables)`` for a table cell."""

    texts: list[str] = []
    nested: list[Any] = []
    for item in _iter_direct_table_items(cell):
        if item.tag == wtag("p"):
            text = clean_cell(_paragraph_plain_text(item, tracked_changes))
            if text:
                texts.append(text)
        elif item.tag == wtag("tbl"):
            nested.append(item)
    return texts, nested


@dataclass(frozen=True)
class DocxTable:
    """One extracted DOCX table with logical grid and merge/header metadata."""

    index: int
    section: int
    paragraph: int
    rows: int
    cols: int
    cells: list[list[str]]
    merged_cells: list[dict[str, Any]] = field(default_factory=list)
    header_rows: list[int] = field(default_factory=list)
    nested: bool = False
    parent: int | None = None
    cell: tuple[int, int] | None = None
    cell_path: list[dict[str, Any]] = field(default_factory=list)

    @property
    def file(self) -> str:
        return table_filename(self.index)

    @property
    def header_row(self) -> bool:
        return bool(self.header_rows)

    def anchor(self) -> dict[str, Any]:
        return {
            "section": self.section,
            "paragraph": self.paragraph,
            "cell_path": [dict(item) for item in self.cell_path],
        }

    def metadata(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "section": self.section,
            "paragraph": self.paragraph,
            "anchor": self.anchor(),
            "rows": self.rows,
            "cols": self.cols,
            "file": self.file,
            "header_row": self.header_row,
            "header_rows": list(self.header_rows),
            "merged": bool(self.merged_cells),
            "merged_cells": [dict(item) for item in self.merged_cells],
            "nested": self.nested,
            "parent": self.parent,
            "cell": list(self.cell) if self.cell is not None else None,
        }


class TableCollector:
    """Extracts tables in document order, recursively handling nested tables."""

    def __init__(self, tracked_changes: str = "final") -> None:
        self.tracked_changes = tracked_changes
        self._slots: dict[int, DocxTable] = {}
        self._next_index = 1

    @property
    def tables(self) -> list[DocxTable]:
        return [self._slots[index] for index in sorted(self._slots)]

    def extract_table(
        self,
        tbl: Any,
        *,
        section: int,
        paragraph: int,
        parent: int | None = None,
        cell: tuple[int, int] | None = None,
        cell_path: list[dict[str, Any]] | None = None,
    ) -> DocxTable:
        index = self._next_index
        self._next_index += 1
        nested = parent is not None
        base_path = [dict(item) for item in (cell_path or [])]

        row_elements = [
            item for item in _iter_direct_table_items(tbl) if item.tag == wtag("tr")
        ]
        grid_cols = 0
        tbl_grid = tbl.find(wtag("tblGrid"))
        if tbl_grid is not None:
            grid_cols = len(list(tbl_grid.findall(wtag("gridCol"))))

        parsed_rows: list[tuple[Any, list[Any]]] = []
        max_span_sum = 0
        for tr in row_elements:
            tcs = [item for item in _iter_direct_table_items(tr) if item.tag == wtag("tc")]
            span_sum = 0
            for tc in tcs:
                tc_pr = tc.find(wtag("tcPr"))
                grid_span = tc_pr.find(wtag("gridSpan")) if tc_pr is not None else None
                if grid_span is not None:
                    span = max(1, _int_value(wattr(grid_span, "val"), 1))
                else:
                    span = 1
                span_sum += span
            max_span_sum = max(max_span_sum, span_sum)
            parsed_rows.append((tr, tcs))

        cols = max(grid_cols, max_span_sum)

        grid_rows: list[list[str]] = []
        merged: list[dict[str, Any]] = []
        active_merges: dict[int, dict[str, Any]] = {}
        header_rows: list[int] = []

        for row_index, (tr, tcs) in enumerate(parsed_rows):
            tr_pr = tr.find(wtag("trPr"))
            if tr_pr is not None and _is_on(tr_pr.find(wtag("tblHeader"))):
                header_rows.append(row_index)
            row_values = [""] * cols
            col_cursor = 0
            touched_merges: set[int] = set()
            for tc in tcs:
                tc_pr = tc.find(wtag("tcPr"))
                span = 1
                vmerge: str | None = None
                if tc_pr is not None:
                    grid_span = tc_pr.find(wtag("gridSpan"))
                    if grid_span is not None:
                        span = max(1, _int_value(wattr(grid_span, "val"), 1))
                    vmerge_el = tc_pr.find(wtag("vMerge"))
                    if vmerge_el is not None:
                        value = (wattr(vmerge_el, "val") or "").lower()
                        vmerge = "restart" if value == "restart" else "continue"
                if col_cursor >= cols:
                    # Defensive: ragged tables never overflow the logical grid.
                    span = 1
                cell_text_parts, nested_tables = _cell_direct_parts(tc, self.tracked_changes)
                text = " ".join(cell_text_parts).strip()
                nested_refs: list[str] = []
                for nested_tbl in nested_tables:
                    nested_table = self.extract_table(
                        nested_tbl,
                        section=section,
                        paragraph=paragraph,
                        parent=index,
                        cell=(row_index, col_cursor),
                        cell_path=base_path
                        + [{"table": index, "row": row_index, "col": col_cursor}],
                    )
                    nested_refs.append(f"[Tabel {nested_table.index}]")
                if nested_refs:
                    marker = " ".join(nested_refs)
                    text = f"{text} {marker}".strip()

                occupies = range(col_cursor, min(col_cursor + span, cols))
                if vmerge == "continue":
                    for col_index in occupies:
                        record = active_merges.get(col_index)
                        if record is not None and id(record) not in touched_merges:
                            record["rowspan"] = max(
                                int(record["rowspan"]),
                                row_index - int(record["row"]) + 1,
                            )
                            touched_merges.add(id(record))
                    # Continuation cells stay empty in the logical grid.
                elif vmerge == "restart":
                    if col_cursor < cols:
                        row_values[col_cursor] = text
                    record = {
                        "row": row_index,
                        "col": col_cursor,
                        "rowspan": 1,
                        "colspan": span,
                        "value": text,
                    }
                    merged.append(record)
                    for col_index in occupies:
                        active_merges[col_index] = record
                else:
                    if col_cursor < cols:
                        row_values[col_cursor] = text
                    if span > 1:
                        merged.append(
                            {
                                "row": row_index,
                                "col": col_cursor,
                                "rowspan": 1,
                                "colspan": span,
                                "value": text,
                            }
                        )
                    for col_index in range(col_cursor, col_cursor + span):
                        active_merges.pop(col_index, None)
                col_cursor += span
            grid_rows.append(row_values)

        merged = [
            item
            for item in merged
            if int(item["rowspan"]) > 1 or int(item["colspan"]) > 1
        ]
        merged.sort(
            key=lambda item: (
                item["row"],
                item["col"],
                item["rowspan"],
                item["colspan"],
            )
        )

        cells = [[clean_cell(value) for value in row] for row in grid_rows]
        table = DocxTable(
            index=index,
            section=section,
            paragraph=paragraph,
            rows=len(cells),
            cols=cols,
            cells=cells,
            merged_cells=merged,
            header_rows=header_rows,
            nested=nested,
            parent=parent,
            cell=cell,
            cell_path=base_path,
        )
        self._slots[index] = table
        return table


def iter_tables_with_anchors(
    opened: OpenedDocx,
    *,
    tracked_changes: str = "final",
) -> tuple[list[DocxTable], int]:
    """Extract all body tables in document order together with section count."""

    sections = split_sections(opened.document_root())
    collector = TableCollector(tracked_changes=tracked_changes)
    paragraph_count = 0
    for section in sections:
        for block in section.blocks:
            if block.tag == wtag("p"):
                paragraph_count += 1
            elif block.tag == wtag("tbl"):
                collector.extract_table(
                    block,
                    section=section.index,
                    paragraph=paragraph_count,
                )
    return collector.tables, len(sections)


def _markdown_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").strip()


def render_table_markdown(table: DocxTable, *, level: int = 3) -> str:
    title = f"Tabel {table.index} (bagian {table.section}) — {table.rows}x{table.cols}"
    if table.nested and table.parent is not None:
        cell_label = f" sel {table.cell[0]},{table.cell[1]}" if table.cell else ""
        title += f" — bersarang di Tabel {table.parent}{cell_label}"
    lines = [f"{'#' * max(1, min(level, 6))} {title}"]
    if not table.cells:
        lines.append("_(tabel kosong)_")
        return "\n".join(lines)
    width = max(len(row) for row in table.cells)
    header = table.cells[0] + [""] * (width - len(table.cells[0]))
    lines.append("| " + " | ".join(_markdown_escape(cell) for cell in header) + " |")
    lines.append("| " + " | ".join("---" for _ in header) + " |")
    for row in table.cells[1:]:
        padded = row + [""] * (width - len(row))
        lines.append("| " + " | ".join(_markdown_escape(cell) for cell in padded) + " |")
    return "\n".join(lines)


def render_tables_markdown(
    tables: list[DocxTable],
    *,
    csv_paths: list[Path] | None = None,
) -> str:
    if not tables:
        return "doreader tables\nTidak ada tabel pada dokumen DOCX ini.\n"
    lines = [f"doreader tables - {len(tables)} tabel (DOCX)"]
    for table in tables:
        lines.append("")
        lines.append(render_table_markdown(table))
        if table.merged_cells:
            merged_desc = ", ".join(
                f"({item['row']},{item['col']}) {item['rowspan']}x{item['colspan']}"
                for item in table.merged_cells
            )
            lines.append(f"Sel gabungan: {merged_desc}")
    if csv_paths:
        lines.append("")
        lines.append("Artefak CSV:")
        for path in csv_paths:
            lines.append(f"- {path}")
    return "\n".join(lines) + "\n"


@dataclass
class WrittenDocxTables:
    tables_dir: Path
    tables_json: Path
    csv_paths: list[Path]
    metadata: list[dict[str, Any]]


def write_docx_tables(
    tables_dir: str | Path,
    tables: list[DocxTable],
    *,
    sections: int,
) -> WrittenDocxTables:
    """Write ``tables.json`` and ``table-NNN.csv`` for DOCX tables."""

    target = Path(tables_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    for stale in target.glob("table-*.csv"):
        if stale.is_file():
            stale.unlink()
    tables_json = target / TABLE_META_FILENAME
    if tables_json.exists():
        tables_json.unlink()

    csv_paths: list[Path] = []
    metadata: list[dict[str, Any]] = []
    for table in tables:
        csv_path = target / table.file
        csv_path.write_text(render_csv(table), encoding="utf-8", newline="")
        csv_paths.append(csv_path)
        entry = table.metadata()
        entry["path"] = str(csv_path)
        metadata.append(entry)

    payload = {
        "schema_version": "1.0",
        "format": "docx",
        "sections": sections,
        "count": len(tables),
        "tables": metadata,
        "notes": (
            "Sel gabungan: teks disimpan di sel kiri-atas, sel tercakup dikosongkan "
            "sehingga jumlah kolom logis tetap. Tabel bersarang diekstrak sebagai entri "
            "terpisah dengan anchor.cell_path."
        ),
    }
    tables_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return WrittenDocxTables(
        tables_dir=target,
        tables_json=tables_json,
        csv_paths=csv_paths,
        metadata=metadata,
    )


def extract_docx_tables(
    detection: Detection,
    *,
    tracked_changes: str = "final",
) -> tuple[list[DocxTable], int, list[str]]:
    opened = open_docx(detection)
    warnings: list[str] = []
    try:
        tables, sections = iter_tables_with_anchors(opened, tracked_changes=tracked_changes)
        for table in tables:
            if table.merged_cells:
                warnings.append(
                    f"Tabel {table.index} berisi {len(table.merged_cells)} sel gabungan "
                    "(gridSpan/vMerge); teks disimpan di sel kiri-atas, sel tercakup "
                    "dikosongkan (lihat merged_cells di tables.json)."
                )
            if table.nested:
                warnings.append(
                    f"Tabel {table.index} adalah tabel bersarang di dalam sel Tabel "
                    f"{table.parent}; diekstrak sebagai entri terpisah."
                )
        return tables, sections, warnings
    finally:
        opened.close()


def run_tables_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    out_dir: str | None,
    output_format: str,
    password: str | None = None,
    tracked_changes: str = "final",
) -> CommandOutput:
    """Handler for ``doreader tables <file>`` (DOCX)."""

    del password  # encrypted Office containers are rejected during detection
    if pages_spec:
        raise UsageError(
            "Opsi --pages hanya berlaku untuk PDF; DOCX tidak memiliki nomor halaman tetap.",
            hint="Hapus --pages dan jalankan ulang.",
            next=["doreader tables --help"],
        )
    tables, sections, table_warnings = extract_docx_tables(
        detection, tracked_changes=tracked_changes
    )
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    warnings.extend(table_warnings)

    bundle_root = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )
    written = write_docx_tables(bundle_root / "tables", tables, sections=sections)
    tables_data: list[dict[str, Any]] = []
    for entry, csv_path in zip(written.metadata, written.csv_paths, strict=True):
        enriched = dict(entry)
        enriched["path"] = str(csv_path)
        tables_data.append(enriched)

    data: dict[str, Any] = {
        "format": "docx",
        "sections": sections,
        "count": len(tables),
        "out_dir": str(written.tables_dir),
        "tables_json": str(written.tables_json),
        "tables": tables_data,
    }

    if output_format == "json":
        markdown = ""
    elif output_format == "csv":
        markdown = "\n\n".join(render_csv(table).rstrip("\n") for table in tables)
        if markdown:
            markdown += "\n"
    else:
        markdown = with_markdown_notices(
            render_tables_markdown(tables, csv_paths=written.csv_paths),
            warnings=warnings,
        )

    return CommandOutput(
        data=data,
        markdown=markdown,
        source=detection.to_source(),
        warnings=warnings,
        next=[],
    )
