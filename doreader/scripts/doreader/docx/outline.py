"""DOCX heading outline extraction."""

from __future__ import annotations

from typing import Any

from ..detect import Detection
from ..pdf.common import with_markdown_notices
from ..pdf.tables import clean_cell
from ..result import CommandOutput
from .body import heading_level, split_sections
from .common import open_docx, wtag
from .tables import _paragraph_plain_text


def extract_docx_outline(detection: Detection) -> tuple[dict[str, Any], int]:
    opened = open_docx(detection)
    try:
        sections = split_sections(opened.document_root())
        items: list[dict[str, Any]] = []
        for section in sections:
            for block in section.blocks:
                if block.tag != wtag("p"):
                    continue
                level = heading_level(block, opened.styles)
                if level is None:
                    continue
                title = clean_cell(_paragraph_plain_text(block, "final"))
                if not title:
                    continue
                items.append({"level": level, "title": title})
        data: dict[str, Any] = {
            "format": "docx",
            "sections": len(sections),
            "has_outline": bool(items),
            "count": len(items),
            "outline": items,
        }
        return data, len(sections)
    finally:
        opened.close()


def render_outline_markdown(data: dict[str, Any]) -> str:
    items = data.get("outline") or []
    if not items:
        return "doreader outline\nDokumen DOCX ini tidak memiliki heading.\n"
    lines = [f"doreader outline - {len(items)} heading"]
    for item in items:
        level = max(1, int(item.get("level", 1)))
        indent = "  " * (level - 1)
        lines.append(f"{indent}- {item.get('title', '')}")
    return "\n".join(lines) + "\n"


def run_outline_command(detection: Detection, *, password: str | None = None) -> CommandOutput:
    """Handler for ``doreader outline <file>`` (DOCX)."""

    del password  # encrypted Office containers are rejected during detection
    data, _ = extract_docx_outline(detection)
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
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
