"""PDF text extraction: page markers, multi-column reading order, modes, normalisation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..detect import Detection
from ..result import CommandOutput, UsageError
from ..util.pages import format_page_list, format_page_spec, parse_page_spec
from ..util.text import truncate_text
from ..util.unicode_norm import collapse_line, normalize_text
from .common import (
    OpenedPdf,
    corrupt_pdf_error,
    ensure_pdf_document,
    open_pdf,
    require_pymupdf,
    with_markdown_notices,
    wrap_pdf_error,
)
from .quality import GarbledResult, PageTextInfo, analyze_page, detect_garbled

TEXT_MODES: tuple[str, ...] = ("plain", "blocks", "layout")

_PAGE_MARKER_RE = re.compile(r"<!-- page: (\d+) -->")
_HORIZONTAL_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class TextSpan:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float


@dataclass(frozen=True)
class TextLine:
    spans: tuple[TextSpan, ...]
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def height(self) -> float:
        return max(self.y1 - self.y0, 1.0)

    @property
    def raw_text(self) -> str:
        return "".join(span.text for span in self.spans)


@dataclass(frozen=True)
class TextBlock:
    lines: tuple[TextLine, ...]

    @property
    def x0(self) -> float:
        return min(line.x0 for line in self.lines)

    @property
    def y0(self) -> float:
        return min(line.y0 for line in self.lines)

    @property
    def x1(self) -> float:
        return max(line.x1 for line in self.lines)

    @property
    def y1(self) -> float:
        return max(line.y1 for line in self.lines)


@dataclass
class PdfTextExtraction:
    """Full rendered text for the selected pages plus extraction diagnostics."""

    text: str
    pages_total: int
    pages: list[int]
    mode: str
    empty_pages: list[int]
    garbled_pages: list[int]
    garbled: GarbledResult
    repaired: bool
    page_infos: list[PageTextInfo] = field(default_factory=list)

    @property
    def garbled_suspected(self) -> bool:
        return self.garbled.suspected or bool(self.garbled_pages)


# ---------------------------------------------------------------------------
# Line extraction and reading order (XY-cut)
# ---------------------------------------------------------------------------


def extract_lines(page: Any) -> list[TextLine]:
    """Collect text lines with geometry from a PyMuPDF page."""

    data = page.get_text("dict", sort=False)
    lines: list[TextLine] = []
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans: list[TextSpan] = []
            for span in line.get("spans", []):
                text = span.get("text") or ""
                if not text:
                    continue
                bbox = span.get("bbox") or line.get("bbox")
                if not bbox or len(bbox) != 4:
                    continue
                x0, y0, x1, y1 = (float(value) for value in bbox)
                size = float(span.get("size") or 0.0)
                spans.append(TextSpan(text=text, x0=x0, y0=y0, x1=x1, y1=y1, size=size))
            if not spans or not any(span.text.strip() for span in spans):
                continue
            line_bbox = line.get("bbox")
            if line_bbox and len(line_bbox) == 4:
                x0, y0, x1, y1 = (float(value) for value in line_bbox)
            else:
                x0 = min(span.x0 for span in spans)
                y0 = min(span.y0 for span in spans)
                x1 = max(span.x1 for span in spans)
                y1 = max(span.y1 for span in spans)
            lines.append(TextLine(spans=tuple(spans), x0=x0, y0=y0, x1=x1, y1=y1))
    return lines


def _vertical_split(
    lines: list[TextLine], min_gap: float
) -> tuple[list[TextLine], list[TextLine]] | None:
    ordered = sorted(lines, key=lambda line: (line.x0, line.y0, line.x1))
    prefix_max = ordered[0].x1
    best_gap = 0.0
    best_index: int | None = None
    for index in range(1, len(ordered)):
        gap = ordered[index].x0 - prefix_max
        if gap > best_gap:
            best_gap = gap
            best_index = index
        if ordered[index].x1 > prefix_max:
            prefix_max = ordered[index].x1
    if best_index is not None and best_gap >= min_gap:
        return ordered[:best_index], ordered[best_index:]
    return None


def _horizontal_split(
    lines: list[TextLine], min_gap: float
) -> tuple[list[TextLine], list[TextLine]] | None:
    ordered = sorted(lines, key=lambda line: (line.y0, line.x0, line.y1))
    prefix_max = ordered[0].y1
    best_gap = 0.0
    best_index: int | None = None
    for index in range(1, len(ordered)):
        gap = ordered[index].y0 - prefix_max
        if gap > best_gap:
            best_gap = gap
            best_index = index
        if ordered[index].y1 > prefix_max:
            prefix_max = ordered[index].y1
    if best_index is not None and best_gap >= min_gap:
        return ordered[:best_index], ordered[best_index:]
    return None


def order_lines(lines: list[TextLine], page_width: float) -> list[TextLine]:
    """Order lines into reading order using recursive XY-cut.

    Vertical gutters (columns) are split before horizontal gaps (rows), so
    multi-column pages are read column by column while full-width headers and
    footers stay outside the columns.
    """

    if len(lines) <= 1:
        return list(lines)
    min_col_gap = max(10.0, min(24.0, float(page_width) * 0.02))
    min_row_gap = 2.0
    result: list[TextLine] = []
    stack: list[list[TextLine]] = [list(lines)]
    while stack:
        group = stack.pop()
        if len(group) <= 1:
            result.extend(group)
            continue
        split = _vertical_split(group, min_col_gap)
        if split is None:
            split = _horizontal_split(group, min_row_gap)
        if split is None:
            result.extend(sorted(group, key=lambda line: (line.y0, line.x0, line.y1, line.x1)))
            continue
        first, second = split
        stack.append(second)
        stack.append(first)
    return result


def _continues_block(previous: TextLine, line: TextLine) -> bool:
    height = max(previous.height, line.height)
    if abs(line.x0 - previous.x0) > max(8.0, 0.8 * height):
        return False
    gap = line.y0 - previous.y1
    if gap < -2.0 or gap > max(18.0, 1.5 * height):
        return False
    overlap = min(line.x1, previous.x1) - max(line.x0, previous.x0)
    return overlap > 0


def group_lines(lines: list[TextLine]) -> list[TextBlock]:
    """Group consecutive reading-order lines into paragraph-like blocks."""

    blocks: list[TextBlock] = []
    current: list[TextLine] = []
    for line in lines:
        if current and not _continues_block(current[-1], line):
            blocks.append(TextBlock(lines=tuple(current)))
            current = []
        current.append(line)
    if current:
        blocks.append(TextBlock(lines=tuple(current)))
    return blocks


def page_blocks(page: Any) -> list[TextBlock]:
    """Extract a page's lines, order them for reading, and group them into blocks."""

    lines = extract_lines(page)
    if not lines:
        return []
    width = float(page.rect.width) if page.rect else 595.0
    return group_lines(order_lines(lines, width))


# ---------------------------------------------------------------------------
# Rendering modes
# ---------------------------------------------------------------------------


def _clean_line_text(line: TextLine) -> str:
    return collapse_line(normalize_text(line.raw_text))


def _render_layout_line(line: TextLine) -> str:
    parts: list[str] = []
    cursor_x: float | None = None
    fallback_size = max(line.height * 0.8, 1.0)
    for span in line.spans:
        text = normalize_text(span.text).replace("\n", " ")
        if not text:
            continue
        size = span.size or fallback_size
        if cursor_x is not None:
            gap = span.x0 - cursor_x
            if gap > max(0.12 * size, 0.5):
                space_width = max(size * 0.5, 1.0)
                count = max(1, int(round(gap / space_width)))
                parts.append(" " * count)
        parts.append(text)
        cursor_x = span.x1
    return "".join(parts).rstrip()


def render_blocks(blocks: list[TextBlock], mode: str) -> str:
    """Render ordered blocks in one of ``plain``, ``blocks`` or ``layout`` mode."""

    rendered_blocks: list[str] = []
    for block in blocks:
        if mode == "plain":
            lines = [_clean_line_text(line) for line in block.lines]
            text = _HORIZONTAL_SPACE_RE.sub(" ", " ".join(part for part in lines if part)).strip()
            if text:
                rendered_blocks.append(text)
        elif mode == "blocks":
            lines = [_clean_line_text(line) for line in block.lines]
            text = "\n".join(line for line in lines if line).strip()
            if text:
                rendered_blocks.append(text)
        else:  # layout
            lines = [_render_layout_line(line) for line in block.lines]
            joined = "\n".join(line for line in lines if line.strip())
            if joined.strip():
                rendered_blocks.append(joined.rstrip())
    return "\n\n".join(rendered_blocks).strip()


def render_page(page: Any, mode: str) -> tuple[str, str]:
    """Return ``(rendered_body, raw_text_sample)`` for one page."""

    blocks = page_blocks(page)
    body = render_blocks(blocks, mode)
    raw_lines = [_clean_line_text(line) for block in blocks for line in block.lines]
    raw_sample = normalize_text(" ".join(raw_lines))
    return body, raw_sample


# ---------------------------------------------------------------------------
# Extraction API
# ---------------------------------------------------------------------------


def _page_text_marker(number: int, body: str) -> str:
    if body:
        return f"<!-- page: {number} -->\n{body}\n<!-- /page -->"
    return f"<!-- page: {number} -->\n<!-- /page -->"


def extract_from_open_pdf(
    opened: OpenedPdf,
    *,
    selected_pages: list[int],
    mode: str,
) -> PdfTextExtraction:
    """Extract text from an already opened/authenticated PDF for selected pages."""

    doc = opened.doc
    parts: list[str] = []
    raw_parts: list[str] = []
    empty_pages: list[int] = []
    garbled_pages: list[int] = []
    page_infos: list[PageTextInfo] = []
    for number in selected_pages:
        try:
            page = doc[number - 1]
            body, raw_sample = render_page(page, mode)
            page_infos.append(analyze_page(page, number, raw_text=raw_sample))
        except Exception as exc:  # noqa: BLE001 - converted to a structured error
            raise wrap_pdf_error(exc, opened.detection) from None
        if not body.strip():
            empty_pages.append(number)
        elif detect_garbled(raw_sample).suspected:
            garbled_pages.append(number)
        if raw_sample:
            raw_parts.append(raw_sample)
        parts.append(_page_text_marker(number, body))
    full_text = "\n\n".join(parts)
    full_text = _MULTI_NEWLINE_RE.sub("\n\n", full_text)
    garbled = detect_garbled("\n".join(raw_parts))
    return PdfTextExtraction(
        text=full_text,
        pages_total=int(doc.page_count),
        pages=list(selected_pages),
        mode=mode,
        empty_pages=empty_pages,
        garbled_pages=garbled_pages,
        garbled=garbled,
        repaired=opened.repaired,
        page_infos=page_infos,
    )


def extract_pdf_text(
    detection: Detection,
    *,
    pages_spec: str | None,
    mode: str,
    password: str | None,
    command: str = "text",
) -> PdfTextExtraction:
    """Open a PDF, validate pages and extract text (used by other pipelines too)."""

    require_pymupdf()
    opened = open_pdf(detection, command=command, password=password)
    try:
        ensure_pdf_document(opened, command=command)
        try:
            page_count = int(opened.doc.page_count)
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        try:
            selected = parse_page_spec(pages_spec, page_count)
        except UsageError as exc:
            if not exc.next and page_count:
                exc.next = [f'doreader {command} "{detection.path}" --pages 1-{page_count}']
            raise
        return extract_from_open_pdf(opened, selected_pages=selected, mode=mode)
    finally:
        opened.close()


# ---------------------------------------------------------------------------
# Command runner
# ---------------------------------------------------------------------------


def truncation_plan(
    full_text: str,
    *,
    max_chars: int,
    path: str,
    selected_pages: list[int],
) -> tuple[str, list[str]]:
    kept_prefix = full_text[:max_chars]
    markers = list(_PAGE_MARKER_RE.finditer(kept_prefix))
    last_page = selected_pages[-1] if selected_pages else 1
    remaining: list[int] = []
    if markers:
        cut_page = int(markers[-1].group(1))
        end_marker = "<!-- /page -->"
        end_index = full_text.find(end_marker, markers[-1].start())
        page_complete = end_index != -1 and end_index + len(end_marker) <= max_chars
        if cut_page in selected_pages:
            position = selected_pages.index(cut_page)
            if page_complete:
                remaining = selected_pages[position + 1 :]
            else:
                remaining = selected_pages[position:]

    if remaining:
        next_spec = format_page_spec(remaining)
        continuation = (
            f'doreader text "{path}" --pages {next_spec} --max-chars {max_chars}'
        )
        hint = f"Gunakan --pages untuk melanjutkan, mis. {continuation}."
        return hint, [continuation]

    continuation = (
        f'doreader text "{path}" --pages {last_page} '
        f"--max-chars {max_chars * 2} --format json"
    )
    hint = (
        f"Naikkan --max-chars atau gunakan --pages {last_page} dengan batas lebih "
        "besar untuk membaca sisa halaman."
    )
    return hint, [continuation]


# Backwards-compatible private alias used by unit tests from E2.
_truncation_plan = truncation_plan


def run_text_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    mode: str,
    max_chars: int,
    password: str | None,
) -> CommandOutput:
    """Handler for ``doreader text <file>`` (PDF)."""

    if max_chars < 1:
        raise UsageError(
            "--max-chars harus berupa bilangan bulat >= 1.",
            hint="Contoh: --max-chars 40000.",
            next=["doreader text --help"],
        )
    extraction = extract_pdf_text(
        detection,
        pages_spec=pages_spec,
        mode=mode,
        password=password,
    )
    full_text = extraction.text
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    if extraction.repaired:
        warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
    if extraction.empty_pages:
        warnings.append(
            f"Halaman {format_page_list(extraction.empty_pages)} tidak memiliki lapisan teks; "
            "pertimbangkan OCR (--ocr auto) atau periksa visual dengan pages."
        )
    if extraction.garbled_suspected:
        pages = extraction.garbled_pages or extraction.pages
        warnings.append(
            f"Teks pada halaman {format_page_list(pages)} terdeteksi kemungkinan rusak/garbled "
            f"(rasio karakter valid {extraction.garbled.valid_ratio:.2f}); pertimbangkan OCR."
        )

    next_steps: list[str] = []
    hint = ""
    truncated = len(full_text) > max_chars
    if truncated:
        hint, next_steps = truncation_plan(
            full_text,
            max_chars=max_chars,
            path=str(detection.path),
            selected_pages=extraction.pages,
        )
        warnings.append(
            f"Keluaran terpotong: menampilkan {max_chars} dari {len(full_text)} karakter."
        )
    limited = truncate_text(full_text, max_chars, hint=hint)
    data = {
        "format": "pdf",
        "mode": mode,
        "pages_total": extraction.pages_total,
        "pages": extraction.pages,
        "truncated": truncated,
        "chars_total": len(full_text),
        "chars_returned": min(max_chars, len(full_text)),
        "text": limited.text,
    }
    return CommandOutput(
        data=data,
        markdown=with_markdown_notices(limited.text, warnings=warnings, next_steps=next_steps),
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )
