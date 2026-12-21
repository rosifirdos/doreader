"""DOCX footnotes, endnotes and comments parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .common import OpenedDocx, is_element, wattr, wtag

_WHITESPACE_RE = re.compile(r"\s+")
_SPECIAL_NOTE_TYPES = {
    "separator",
    "continuationseparator",
    "continuationnotice",
}


@dataclass
class NoteEntry:
    id: str
    kind: str  # "footnote" | "endnote"
    element: Any
    text: str = ""


@dataclass
class CommentEntry:
    id: str
    author: str | None
    date: str | None
    initials: str | None
    text: str
    element: Any
    anchor: dict[str, Any] = field(default_factory=dict)


def _paragraph_plain_text(paragraph: Any) -> str:
    """Extract plain text from a notes/comments paragraph (tracked changes final)."""

    parts: list[str] = []

    def walk(node: Any) -> None:
        for child in node:
            if not is_element(child):
                continue
            tag = child.tag
            if tag in (wtag("pPr"), wtag("rPr")):
                continue
            if tag in (wtag("del"), wtag("moveFrom")):
                continue
            if tag == wtag("t"):
                parts.append(child.text or "")
            elif tag == wtag("tab"):
                parts.append(" ")
            elif tag in (wtag("br"), wtag("cr")):
                parts.append(" ")
            elif tag == wtag("noBreakHyphen"):
                parts.append("-")
            elif tag in (
                wtag("r"),
                wtag("ins"),
                wtag("moveTo"),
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


def _element_plain_text(element: Any) -> str:
    paragraphs = []
    for paragraph in element.iter(wtag("p")):
        text = _paragraph_plain_text(paragraph).strip()
        if text:
            paragraphs.append(text)
    joined = " ".join(paragraphs)
    return _WHITESPACE_RE.sub(" ", joined).strip()


def _parse_notes_part(opened: OpenedDocx, part_name: str, kind: str) -> dict[str, NoteEntry]:
    root = opened.read_xml(part_name)
    entries: dict[str, NoteEntry] = {}
    if root is None:
        return entries
    tag = wtag("footnote") if kind == "footnote" else wtag("endnote")
    for node in root.findall(tag):
        note_id = wattr(node, "id")
        if note_id is None:
            continue
        note_type = (wattr(node, "type") or "").lower()
        if note_type in _SPECIAL_NOTE_TYPES or note_id in ("-1", "0"):
            continue
        entries[note_id] = NoteEntry(
            id=note_id,
            kind=kind,
            element=node,
            text=_element_plain_text(node),
        )
    return entries


def parse_footnotes(opened: OpenedDocx) -> dict[str, NoteEntry]:
    return _parse_notes_part(opened, "word/footnotes.xml", "footnote")


def parse_endnotes(opened: OpenedDocx) -> dict[str, NoteEntry]:
    return _parse_notes_part(opened, "word/endnotes.xml", "endnote")


def parse_comments(opened: OpenedDocx) -> list[CommentEntry]:
    root = opened.read_xml("word/comments.xml")
    entries: list[CommentEntry] = []
    if root is None:
        return entries
    for node in root.findall(wtag("comment")):
        comment_id = wattr(node, "id")
        if comment_id is None:
            continue
        entries.append(
            CommentEntry(
                id=comment_id,
                author=(wattr(node, "author") or "").strip() or None,
                date=(wattr(node, "date") or "").strip() or None,
                initials=(wattr(node, "initials") or "").strip() or None,
                text=_element_plain_text(node),
                element=node,
            )
        )
    return entries


def count_notes(opened: OpenedDocx) -> tuple[int, int, int]:
    """Return ``(footnotes, endnotes, comments)`` counts for inspect."""

    return (
        len(parse_footnotes(opened)),
        len(parse_endnotes(opened)),
        len(parse_comments(opened)),
    )


def comment_date_display(date: str | None) -> str:
    if not date:
        return "-"
    return date[:10]
