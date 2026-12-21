"""Shared DOCX body traversal helpers: sections, blocks, headings and lists."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .common import Styles, is_element, wattr, wtag

_CONTAINER_TAGS = {
    wtag("sdt"),
    wtag("sdtContent"),
    wtag("customXml"),
}
_HEADING_RE = re.compile(r"heading[\s_-]*([1-9])", re.IGNORECASE)
_LIST_STYLE_RE = re.compile(r"^list[\s_-]*(bullet|number)[\s_-]*([1-9])?$", re.IGNORECASE)


@dataclass
class SectionBlocks:
    """One DOCX section: its block elements (paragraphs/tables) and sectPr."""

    index: int
    blocks: list[Any] = field(default_factory=list)
    sect_pr: Any | None = None

    @property
    def title_page(self) -> bool:
        if self.sect_pr is None:
            return False
        node = self.sect_pr.find(wtag("titlePg"))
        if node is None:
            return False
        val = (wattr(node, "val") or "").lower()
        return val not in ("0", "false", "off")


def split_sections(root: Any) -> list[SectionBlocks]:
    """Split the document body into sections preserving block order."""

    if root is None:
        return []
    body = root.find(wtag("body"))
    if body is None:
        return []

    sections: list[SectionBlocks] = []
    current: list[Any] = []

    def visit(container: Any) -> None:
        nonlocal current
        for child in container:
            if not is_element(child):
                continue
            tag = child.tag
            if tag == wtag("p"):
                current.append(child)
                ppr = child.find(wtag("pPr"))
                sect_pr = ppr.find(wtag("sectPr")) if ppr is not None else None
                if sect_pr is not None:
                    sections.append(
                        SectionBlocks(index=len(sections) + 1, blocks=current, sect_pr=sect_pr)
                    )
                    current = []
            elif tag == wtag("tbl"):
                current.append(child)
            elif tag in _CONTAINER_TAGS:
                visit(child)

    visit(body)
    final_sect_pr = body.find(wtag("sectPr"))
    if current or final_sect_pr is not None or not sections:
        sections.append(
            SectionBlocks(index=len(sections) + 1, blocks=current, sect_pr=final_sect_pr)
        )
    return sections


def _style_id(paragraph: Any) -> str | None:
    ppr = paragraph.find(wtag("pPr"))
    if ppr is None:
        return None
    style = ppr.find(wtag("pStyle"))
    if style is None:
        return None
    return wattr(style, "val")


def heading_level(paragraph: Any, styles: Styles) -> int | None:
    """Return a 1-based heading level (clamped to 6) or ``None``."""

    ppr = paragraph.find(wtag("pPr"))
    if ppr is not None:
        outline = ppr.find(wtag("outlineLvl"))
        if outline is not None:
            raw = wattr(outline, "val")
            try:
                value = int(raw) if raw is not None else 9
            except ValueError:
                value = 9
            if 0 <= value <= 8:
                return min(value + 1, 6)
            if value == 9:
                return None
    style_id = _style_id(paragraph)
    level = styles.outline_level(style_id)
    if level is not None:
        if 0 <= level <= 8:
            return min(level + 1, 6)
        return None
    candidates = [styles.name(style_id), style_id]
    for candidate in candidates:
        if not candidate:
            continue
        match = _HEADING_RE.search(candidate.strip())
        if match:
            return min(int(match.group(1)), 6)
    return None


@dataclass(frozen=True)
class ListInfo:
    num_id: str | None
    ilvl: int
    ordered: bool
    start: int
    style_id: str | None = None


def _int_or_none(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _list_style_match(style_id: str | None, name: str | None) -> tuple[str, int] | None:
    for candidate in (name, style_id):
        if not candidate:
            continue
        match = _LIST_STYLE_RE.match(candidate.strip())
        if match:
            kind = match.group(1).lower()
            suffix = match.group(2)
            level = int(suffix) - 1 if suffix else 0
            return kind, max(0, level)
    return None


def list_info(paragraph: Any, styles: Styles, numbering: Any) -> ListInfo | None:
    """Detect whether a paragraph is part of a bullet/numbered list."""

    ppr = paragraph.find(wtag("pPr"))
    num_id: str | None = None
    ilvl: int | None = None
    if ppr is not None:
        numpr = ppr.find(wtag("numPr"))
        if numpr is not None:
            num = numpr.find(wtag("numId"))
            if num is not None:
                num_id = wattr(num, "val")
            level_el = numpr.find(wtag("ilvl"))
            if level_el is not None:
                ilvl = _int_or_none(wattr(level_el, "val"))
    style_id = _style_id(paragraph)
    style_name = styles.name(style_id)
    style_num_id, style_ilvl = styles.num_pr(style_id)
    if num_id is None:
        num_id = style_num_id
    if ilvl is None:
        ilvl = style_ilvl
    style_match = _list_style_match(style_id, style_name)
    if ilvl is None and style_match is not None:
        ilvl = style_match[1]
    if num_id == "0":
        num_id = None
    if num_id is None and style_match is None:
        return None
    level_index = max(0, ilvl or 0)
    level = numbering.level(num_id, level_index) if num_id else None
    num_fmt = (level.num_fmt if level else "") or ""
    if num_fmt.lower() == "bullet":
        ordered = False
    elif num_fmt and num_fmt.lower() not in ("none", "bullet"):
        ordered = True
    elif style_match is not None:
        ordered = style_match[0] == "number"
    else:
        combined = f"{style_id or ''} {style_name or ''}".lower()
        ordered = "bullet" not in combined
    start = level.start if level else 1
    return ListInfo(
        num_id=num_id,
        ilvl=level_index,
        ordered=ordered,
        start=start,
        style_id=style_id,
    )
