"""DOCX structural inspection: counts, validation, metadata summary, recommendations."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..util.paths import default_out_dir
from ..util.slug import slugify
from .common import (
    A,
    OpenedDocx,
    V,
    open_docx,
    wtag,
)
from .headers import count_header_footer_parts
from .metadata import extract_docx_metadata, inspect_metadata_summary
from .notes import count_notes

_IMAGE_TAGS = {f"{{{A}}}blip", f"{{{V}}}imagedata"}


@dataclass
class DocxInspection:
    fields: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    next: list[str] = field(default_factory=list)


def _count_inline_images(root: Any) -> int:
    count = 0
    for node in root.iter():
        if getattr(node, "tag", None) in _IMAGE_TAGS:
            count += 1
    return count


def _count_images(opened: OpenedDocx, body_root: Any) -> int:
    count = _count_inline_images(body_root)
    # Images can also live inside headers and footers; count each referenced part once.
    names = getattr(opened, "_member_names", set())
    for name in sorted(names):
        if name.startswith("word/header") or name.startswith("word/footer"):
            if not name.endswith(".xml"):
                continue
            part_root = opened.read_xml(name)
            if part_root is not None:
                count += _count_inline_images(part_root)
    return count


def _default_out_for_path(path: str) -> str:
    return str(default_out_dir(slugify(Path(path).stem)))


def _next_commands(path: str, *, has_headings: bool) -> list[str]:
    out_dir = _default_out_for_path(path)
    steps = [
        f'doreader read "{path}" --out "{out_dir}" --format json',
        f'doreader text "{path}" --format md',
    ]
    if has_headings:
        steps.append(f'doreader outline "{path}" --format json')
    return steps


def inspect_docx(detection: Detection) -> DocxInspection:
    """Inspect a DOCX: validate OOXML and collect element counts + metadata."""

    opened = open_docx(detection)
    try:
        root = opened.document_root()
        body = root.find(wtag("body"))
        if body is None:
            from .common import not_docx_error

            raise not_docx_error(detection, reason="missing-body")

        sections = sum(1 for _ in root.iter(wtag("sectPr")))
        if sections == 0:
            sections = 1
        paragraphs = sum(1 for _ in root.iter(wtag("p")))
        tables = sum(1 for _ in root.iter(wtag("tbl")))
        images = _count_images(opened, body)
        headers_count, footers_count = count_header_footer_parts(opened)
        footnotes_count, endnotes_count, comments_count = count_notes(opened)
        metadata = inspect_metadata_summary(extract_docx_metadata(opened))

        # A lightweight heading probe for next-step suggestions.
        from .body import heading_level, split_sections

        has_headings = False
        for section in split_sections(root):
            for block in section.blocks:
                if block.tag == wtag("p") and heading_level(block, opened.styles) is not None:
                    has_headings = True
                    break
            if has_headings:
                break

        fields: dict[str, Any] = {
            "sections": sections,
            "paragraphs": paragraphs,
            "tables": tables,
            "images": images,
            "headers": headers_count,
            "footers": footers_count,
            "headers_footers": {"headers": headers_count, "footers": footers_count},
            "has_headers": headers_count > 0,
            "has_footers": footers_count > 0,
            "footnotes": footnotes_count,
            "endnotes": endnotes_count,
            "comments": comments_count,
            "has_comments": comments_count > 0,
            "metadata": metadata,
            "recommended": "read",
        }
        warnings: list[str] = []
        if tables == 0:
            pass
        next_steps = _next_commands(str(detection.path), has_headings=has_headings)
        return DocxInspection(fields=fields, warnings=warnings, next=next_steps)
    finally:
        opened.close()
