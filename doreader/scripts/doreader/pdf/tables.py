"""PDF table extraction via pdfplumber (CSV/JSON/Markdown + merged-cell metadata)."""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..result import (
    CommandOutput,
    MissingDependencyError,
    UsageError,
)
from ..util.pages import format_page_list, format_page_spec, parse_page_spec
from ..util.paths import default_out_dir
from ..util.slug import slugify
from ..util.unicode_norm import normalize_text
from .common import (
    OpenedPdf,
    corrupt_pdf_error,
    ensure_pdf_document,
    open_pdf,
    with_markdown_notices,
)

_WHITESPACE_RE = re.compile(r"\s+")

PDFPLUMBER_HINT = "Jalankan: pip install -r requirements.txt"
TABLE_META_FILENAME = "tables.json"


def require_pdfplumber() -> Any:
    """Import pdfplumber lazily or raise a structured exit-code-5 error."""

    try:
        import pdfplumber  # type: ignore[import-not-found]
    except ImportError:
        raise MissingDependencyError(
            "Pustaka pdfplumber belum terpasang; ekstraksi tabel PDF tidak dapat dijalankan.",
            hint=PDFPLUMBER_HINT,
            next=[PDFPLUMBER_HINT, "doreader doctor"],
            details={"package": "pdfplumber"},
        ) from None
    return pdfplumber


def clean_cell(value: Any) -> str:
    """Normalise a table cell to a single-line string (``None`` -> ``""``)."""

    if value is None:
        return ""
    text = normalize_text(str(value))
    return _WHITESPACE_RE.sub(" ", text).strip()


def table_filename(index: int) -> str:
    """Deterministic CSV filename for a 1-based table index."""

    return f"table-{index:03d}.csv"


@dataclass(frozen=True)
class ExtractedTable:
    """One extracted table with its normalised grid and merge metadata."""

    index: int
    page: int
    rows: int
    cols: int
    bbox: tuple[float, float, float, float]
    cells: list[list[str]]
    merged_cells: list[dict[str, Any]] = field(default_factory=list)

    @property
    def file(self) -> str:
        return table_filename(self.index)

    def metadata(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "page": self.page,
            "rows": self.rows,
            "cols": self.cols,
            "bbox": [round(float(value), 2) for value in self.bbox],
            "file": self.file,
            "merged": bool(self.merged_cells),
            "merged_cells": [dict(item) for item in self.merged_cells],
        }


@dataclass
class PdfTablesResult:
    """Result of extracting tables from a PDF."""

    tables: list[ExtractedTable]
    pages_total: int
    pages: list[int]
    repaired: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class WrittenTables:
    """Artifacts written to disk for a set of tables."""

    tables_dir: Path
    tables_json: Path
    csv_paths: list[Path]
    metadata: list[dict[str, Any]]


def _unique_edges(values: list[float], *, tolerance: float = 0.5) -> list[float]:
    """Cluster coordinates into sorted grid-line positions."""

    ordered = sorted(float(value) for value in values)
    edges: list[float] = []
    for value in ordered:
        if edges and abs(value - edges[-1]) <= tolerance:
            continue
        edges.append(value)
    return edges


def _edge_index(edges: list[float], value: float, *, tolerance: float = 1.0) -> int | None:
    for index, edge in enumerate(edges):
        if abs(edge - float(value)) <= tolerance:
            return index
    return None


def _detect_merged_cells(
    plumber_table: Any,
    *,
    grid: list[list[str]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Detect cells spanning multiple logical rows/columns from pdfplumber geometry.

    Returns ``(merged_cells, warnings)``. Coordinates that cannot be aligned to
    a consistent grid are reported as uncertain instead of silently dropping
    columns.
    """

    cells = [bbox for bbox in getattr(plumber_table, "cells", []) or [] if bbox]
    if not cells:
        return [], []
    xs = _unique_edges([float(value) for bbox in cells for value in (bbox[0], bbox[2])])
    ys = _unique_edges([float(value) for bbox in cells for value in (bbox[1], bbox[3])])
    if len(xs) < 2 or len(ys) < 2:
        return [], ["Geometri tabel tidak dapat dipetakan ke grid; struktur ditandai tidak pasti."]

    merged: list[dict[str, Any]] = []
    seen: set[tuple[int, int, int, int]] = set()
    warnings: list[str] = []
    for bbox in cells:
        c0 = _edge_index(xs, bbox[0])
        c1 = _edge_index(xs, bbox[2])
        r0 = _edge_index(ys, bbox[1])
        r1 = _edge_index(ys, bbox[3])
        if None in (c0, c1, r0, r1) or c1 <= c0 or r1 <= r0:
            warnings.append(
                "Sebagian batas sel tabel tidak sejajar dengan grid; struktur ditandai tidak pasti."
            )
            continue
        rowspan = int(r1 - r0)
        colspan = int(c1 - c0)
        if rowspan <= 1 and colspan <= 1:
            continue
        key = (int(r0), int(c0), rowspan, colspan)
        if key in seen:
            continue
        seen.add(key)
        value = ""
        if 0 <= r0 < len(grid) and 0 <= c0 < len(grid[r0]):
            value = grid[int(r0)][int(c0)]
        merged.append(
            {
                "row": int(r0),
                "col": int(c0),
                "rowspan": rowspan,
                "colspan": colspan,
                "value": value,
            }
        )
    merged.sort(key=lambda item: (item["row"], item["col"], item["rowspan"], item["colspan"]))
    return merged, warnings


def _normalise_grid(raw_rows: list[list[Any]]) -> tuple[list[list[str]], bool]:
    if not raw_rows:
        return [], False
    widths = [len(row) for row in raw_rows]
    cols = max(widths) if widths else 0
    ragged = any(width != cols for width in widths)
    grid: list[list[str]] = []
    for row in raw_rows:
        cleaned = [clean_cell(value) for value in row]
        if len(cleaned) < cols:
            cleaned.extend([""] * (cols - len(cleaned)))
        grid.append(cleaned)
    return grid, ragged


def _table_bbox(plumber_table: Any) -> tuple[float, float, float, float]:
    bbox = getattr(plumber_table, "bbox", None) or (0.0, 0.0, 0.0, 0.0)
    return tuple(float(value) for value in bbox[:4])  # type: ignore[return-value]


def _open_pdfplumber(opened: OpenedPdf, detection: Detection, password: str | None) -> Any:
    pdfplumber_module = require_pdfplumber()
    try:
        return pdfplumber_module.open(str(detection.path), password=password or "")
    except Exception:
        # PDFs repaired in memory by PyMuPDF may still confuse pdfminer; retry with clean bytes.
        try:
            data = opened.doc.tobytes()
            return pdfplumber_module.open(io.BytesIO(data), password=password or "")
        except Exception:
            raise corrupt_pdf_error(detection) from None


def extract_pdf_tables(
    detection: Detection,
    *,
    pages_spec: str | None,
    password: str | None,
) -> PdfTablesResult:
    """Extract tables from selected PDF pages in deterministic order."""

    require_pdfplumber()
    opened = open_pdf(detection, command="tables", password=password)
    warnings: list[str] = []
    try:
        ensure_pdf_document(opened, command="tables")
        try:
            page_count = int(opened.doc.page_count)
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        try:
            selected = parse_page_spec(pages_spec, page_count)
        except UsageError as exc:
            if not exc.next and page_count:
                exc.next = [f'doreader tables "{detection.path}" --pages 1-{page_count}']
            raise

        plumber_pdf = _open_pdfplumber(opened, detection, password)
        tables: list[ExtractedTable] = []
        try:
            for page_number in selected:
                try:
                    page = plumber_pdf.pages[page_number - 1]
                    found = page.find_tables() or []
                except Exception as exc:  # noqa: BLE001 - convert one bad page into a warning
                    warnings.append(
                        f"Halaman {page_number}: gagal mengekstrak tabel ({type(exc).__name__}); "
                        "gunakan 'doreader pages' untuk pemeriksaan visual."
                    )
                    continue
                ordered = sorted(
                    found,
                    key=lambda item: (
                        round(float(item.bbox[1]), 2),
                        round(float(item.bbox[0]), 2),
                        round(float(item.bbox[3]), 2),
                        round(float(item.bbox[2]), 2),
                    ),
                )
                for plumber_table in ordered:
                    try:
                        raw_rows = plumber_table.extract()
                    except Exception as exc:  # noqa: BLE001
                        warnings.append(
                            f"Halaman {page_number}: gagal membaca isi tabel "
                            f"({type(exc).__name__}); gunakan 'doreader pages'."
                        )
                        continue
                    grid, ragged = _normalise_grid(raw_rows or [])
                    if not grid or not any(any(cell for cell in row) for row in grid):
                        continue
                    merged, geometry_warnings = _detect_merged_cells(
                        plumber_table,
                        grid=grid,
                    )
                    index = len(tables) + 1
                    rows = len(grid)
                    cols = max((len(row) for row in grid), default=0)
                    table = ExtractedTable(
                        index=index,
                        page=page_number,
                        rows=rows,
                        cols=cols,
                        bbox=_table_bbox(plumber_table),
                        cells=grid,
                        merged_cells=merged,
                    )
                    tables.append(table)
                    if merged:
                        warnings.append(
                            f"Tabel {index} (hal. {page_number}) berisi {len(merged)} sel "
                            "gabungan (colspan/rowspan); teks disimpan di sel kiri-atas, sel "
                            "yang tercakup dikosongkan (lihat merged_cells di tables.json)."
                        )
                    elif any(value is None for row in raw_rows for value in row):
                        warnings.append(
                            f"Tabel {index} (hal. {page_number}) memiliki sel kosong yang "
                            "mungkin hasil gabungan; struktur ditandai tidak pasti."
                        )
                    if ragged:
                        warnings.append(
                            f"Tabel {index} (hal. {page_number}) memiliki jumlah sel per baris "
                            "tidak konsisten; kolom kosong ditambahkan agar grid tetap konsisten."
                        )
                    warnings.extend(
                        f"Tabel {index} (hal. {page_number}): {message}"
                        for message in geometry_warnings
                    )
        finally:
            try:
                plumber_pdf.close()
            except Exception:  # pragma: no cover - closing must not mask results
                pass

        return PdfTablesResult(
            tables=tables,
            pages_total=page_count,
            pages=list(selected),
            repaired=opened.repaired,
            warnings=warnings,
        )
    finally:
        opened.close()


# ---------------------------------------------------------------------------
# Serialisation / file output
# ---------------------------------------------------------------------------


def render_csv(table: ExtractedTable) -> str:
    """Render a table grid as UTF-8 CSV with ``\\n`` line endings."""

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    for row in table.cells:
        writer.writerow(row)
    return buffer.getvalue()


def _markdown_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").strip()


def render_table_markdown(table: ExtractedTable) -> str:
    """Render one table as a Markdown pipe table."""

    lines = [f"### Tabel {table.index} (hal. {table.page}) — {table.rows}x{table.cols}"]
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
    tables: list[ExtractedTable],
    *,
    csv_paths: list[Path] | None = None,
) -> str:
    if not tables:
        return "doreader tables\nTidak ada tabel yang terdeteksi pada halaman yang dipilih.\n"
    pages = sorted({table.page for table in tables})
    lines = [
        f"doreader tables - {len(tables)} tabel (halaman {format_page_list(pages)})",
    ]
    for table in tables:
        lines.append("")
        lines.append(render_table_markdown(table))
    if csv_paths:
        lines.append("")
        lines.append("Artefak CSV:")
        for path in csv_paths:
            lines.append(f"- {path}")
    return "\n".join(lines) + "\n"


def write_tables(
    tables_dir: str | Path,
    tables: list[ExtractedTable],
    *,
    pages: list[int],
    page_count: int,
) -> WrittenTables:
    """Write ``tables.json`` and ``table-NNN.csv`` into ``tables_dir``.

    Existing managed artifacts (``table-*.csv`` and ``tables.json``) are replaced
    so repeated runs stay deterministic and never leave stale tables behind.
    """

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
        "format": "pdf",
        "pages_total": page_count,
        "pages": list(pages),
        "count": len(tables),
        "tables": metadata,
    }
    tables_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return WrittenTables(
        tables_dir=target,
        tables_json=tables_json,
        csv_paths=csv_paths,
        metadata=metadata,
    )


def default_tables_dir(detection: Detection) -> Path:
    return default_out_dir(slugify(detection.path.stem)) / "tables"


def run_tables_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    out_dir: str | None,
    output_format: str,
    password: str | None = None,
) -> CommandOutput:
    """Handler for ``doreader tables <file>`` (PDF)."""

    result = extract_pdf_tables(detection, pages_spec=pages_spec, password=password)
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    if result.repaired:
        warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
    warnings.extend(result.warnings)

    bundle_root = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )
    tables_dir = bundle_root / "tables"
    written = write_tables(
        tables_dir,
        result.tables,
        pages=result.pages,
        page_count=result.pages_total,
    )

    tables_data: list[dict[str, Any]] = []
    for entry, csv_path in zip(written.metadata, written.csv_paths, strict=True):
        enriched = dict(entry)
        enriched["path"] = str(csv_path)
        tables_data.append(enriched)

    next_steps: list[str] = []
    if not result.tables:
        page_spec = format_page_spec(result.pages)
        default_pages_dir = default_out_dir(slugify(detection.path.stem)) / "pages"
        pages_cmd = (
            f'doreader pages "{detection.path}" --pages {page_spec} --dpi 150 '
            f'--out "{default_pages_dir}"'
        )
        warnings.append(
            "Tidak ada tabel yang terdeteksi pada halaman yang dipilih; gunakan "
            f"'doreader pages' untuk pemeriksaan visual: {pages_cmd}"
        )
        next_steps.append(pages_cmd)

    data: dict[str, Any] = {
        "format": "pdf",
        "pages_total": result.pages_total,
        "pages": result.pages,
        "count": len(result.tables),
        "out_dir": str(written.tables_dir),
        "tables_json": str(written.tables_json),
        "tables": tables_data,
    }

    if output_format == "json":
        markdown = ""
    elif output_format == "csv":
        # Multiple tables are separated by a blank line; one table = pure CSV.
        markdown = "\n\n".join(render_csv(table).rstrip("\n") for table in result.tables)
        if markdown:
            markdown += "\n"
    else:
        markdown = with_markdown_notices(
            render_tables_markdown(result.tables, csv_paths=written.csv_paths),
            warnings=warnings,
            next_steps=next_steps,
        )

    return CommandOutput(
        data=data,
        markdown=markdown,
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )
