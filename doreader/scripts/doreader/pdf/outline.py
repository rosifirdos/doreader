"""PDF outline / bookmark extraction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..detect import Detection
from ..result import CommandOutput
from ..util.unicode_norm import collapse_line, normalize_text
from .common import (
    corrupt_pdf_error,
    ensure_pdf_document,
    open_pdf,
    require_pymupdf,
    with_markdown_notices,
)


def _clean_title(title: Any) -> str:
    cleaned = collapse_line(normalize_text(str(title or "")))
    return cleaned or "(tanpa judul)"


@dataclass(frozen=True)
class PdfOutline:
    """Outline payload plus facts discovered while opening the PDF."""

    data: dict[str, Any]
    repaired: bool


def extract_pdf_outline(detection: Detection, *, password: str | None) -> PdfOutline:
    """Return the PDF bookmark tree as ``[{level, title, page}]`` items."""

    require_pymupdf()
    opened = open_pdf(detection, command="outline", password=password)
    try:
        ensure_pdf_document(opened, command="outline")
        doc = opened.doc
        try:
            page_count = int(doc.page_count)
            toc = doc.get_toc(simple=True) or []
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        items: list[dict[str, Any]] = []
        for entry in toc:
            if not isinstance(entry, (list, tuple)) or len(entry) < 3:
                continue
            level = int(entry[0])
            title = _clean_title(entry[1])
            raw_page = entry[2]
            try:
                page_number = int(raw_page)
            except (TypeError, ValueError):
                page_number = -1
            if page_number < 1 or (page_count and page_number > page_count):
                page_number = None
            items.append({"level": max(1, level), "title": title, "page": page_number})
        data = {
            "format": "pdf",
            "pages": page_count,
            "has_outline": bool(items),
            "count": len(items),
            "outline": items,
        }
        return PdfOutline(data=data, repaired=opened.repaired)
    finally:
        opened.close()


def render_outline_markdown(data: dict[str, Any]) -> str:
    items = data.get("outline") or []
    if not items:
        return "doreader outline\nTidak ada bookmark/outline pada PDF ini.\n"
    lines = [f"doreader outline - {len(items)} bookmark"]
    for item in items:
        indent = "  " * (max(1, int(item.get("level", 1))) - 1)
        page = item.get("page")
        page_label = f"[hal. {page}]" if page is not None else "[hal. ?]"
        lines.append(f"{indent}- {page_label} {item.get('title', '')}")
    return "\n".join(lines) + "\n"


def run_outline_command(detection: Detection, *, password: str | None) -> CommandOutput:
    """Handler for ``doreader outline <file>`` (PDF)."""

    result = extract_pdf_outline(detection, password=password)
    data = result.data
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    if result.repaired:
        warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
    next_steps: list[str] = []
    if not data["has_outline"]:
        next_steps.append(f'doreader text "{detection.path}" --format md')
    return CommandOutput(
        data=data,
        markdown=with_markdown_notices(
            render_outline_markdown(data), warnings=warnings, next_steps=next_steps
        ),
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )
