"""DOCX header/footer part rendering with PAGE/NUMPAGES field placeholders."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..util.unicode_norm import normalize_text
from .common import (
    OpenedDocx,
    is_element,
    rattr,
    wattr,
    wtag,
)

HEADER_FOOTER_TYPES: tuple[str, ...] = ("default", "first", "even")


@dataclass
class HeaderFooterContent:
    text: str = ""
    fields: list[str] = field(default_factory=list)


@dataclass
class HeaderFooterInfo:
    type: str
    present: bool = False
    linked_to_previous: bool = False
    part: str | None = None
    text: str | None = None
    fields: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "present": self.present,
            "linked_to_previous": self.linked_to_previous,
            "part": self.part,
            "fields": list(self.fields),
            "text": self.text,
        }


def field_placeholder(instr: str | None) -> tuple[str, str | None]:
    """Return ``(placeholder, field_name)`` for a Word field instruction."""

    cleaned = " ".join((instr or "").split())
    if not cleaned:
        return "{{FIELD}}", "FIELD"
    first = cleaned.split(" ", 1)[0].upper()
    if first.startswith("="):
        first = "FORMULA"
    return "{{" + first + "}}", first


def collect_header_footer_refs(
    opened: OpenedDocx, sect_pr: Any | None
) -> tuple[dict[str, str], dict[str, str]]:
    """Return explicit header/footer part references for one ``w:sectPr``."""

    headers: dict[str, str] = {}
    footers: dict[str, str] = {}
    if sect_pr is None:
        return headers, footers
    for ref in sect_pr.findall(wtag("headerReference")):
        kind = (wattr(ref, "type") or "default").lower()
        target = opened.relationship_target("word/document.xml", rattr(ref, "id"))
        if target:
            headers[kind] = target
    for ref in sect_pr.findall(wtag("footerReference")):
        kind = (wattr(ref, "type") or "default").lower()
        target = opened.relationship_target("word/document.xml", rattr(ref, "id"))
        if target:
            footers[kind] = target
    return headers, footers


class _PartRenderer:
    def __init__(self, opened: OpenedDocx, part_name: str, tracked_changes: str) -> None:
        self.opened = opened
        self.part_name = part_name
        self.tracked_changes = tracked_changes
        self.fields: list[str] = []
        self._field_state: list[dict[str, Any]] = []
        self._block_lines: list[str] = []

    def _emit_field(self, instr: str | None) -> str:
        placeholder, name = field_placeholder(instr)
        if name and name not in self.fields:
            self.fields.append(name)
        return placeholder

    def render(self) -> HeaderFooterContent:
        root = self.opened.read_xml(self.part_name)
        if root is None:
            return HeaderFooterContent()
        self._render_blocks(root)
        text = "\n".join(line for line in self._block_lines if line is not None)
        text = normalize_text(text)
        lines = [line.rstrip() for line in text.splitlines()]
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        return HeaderFooterContent(text="\n".join(lines).strip(), fields=list(self.fields))

    def _render_blocks(self, parent: Any) -> None:
        for child in parent:
            if not is_element(child):
                continue
            if child.tag == wtag("p"):
                line = self._render_paragraph(child)
                if line.strip():
                    self._block_lines.append(line.strip())
            elif child.tag == wtag("tbl"):
                table_md = self._render_table(child)
                if table_md:
                    self._block_lines.append(table_md)
            elif child.tag in (wtag("sdt"), wtag("sdtContent"), wtag("customXml")):
                self._render_blocks(child)

    def _render_table(self, tbl: Any) -> str:
        rows: list[list[str]] = []
        for tr in tbl.findall(wtag("tr")):
            row: list[str] = []
            for tc in tr.findall(wtag("tc")):
                texts = []
                for p in tc.iter(wtag("p")):
                    line = self._render_paragraph(p).strip()
                    if line:
                        texts.append(line)
                row.append(" ".join(texts))
            if row:
                rows.append(row)
        if not rows:
            return ""
        width = max(len(row) for row in rows)
        rows = [row + [""] * (width - len(row)) for row in rows]
        lines = ["| " + " | ".join(cell.replace("|", "\\|") for cell in rows[0]) + " |"]
        lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
        for row in rows[1:]:
            lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |")
        return "\n".join(lines)

    def _render_paragraph(self, paragraph: Any) -> str:
        parts: list[str] = []
        self._render_children(paragraph, parts)
        text = "".join(parts)
        # Unmatched field markers should never hide header content completely.
        return normalize_text(text).strip()

    def _render_children(self, parent: Any, parts: list[str]) -> None:
        for child in parent:
            if not is_element(child):
                continue
            tag = child.tag
            if tag == wtag("pPr"):
                continue
            if tag == wtag("fldSimple"):
                parts.append(self._emit_field(wattr(child, "instr")))
                continue
            if tag == wtag("hyperlink"):
                self._render_children(child, parts)
                continue
            if tag == wtag("ins") or tag == wtag("moveTo"):
                self._render_children(child, parts)
                continue
            if tag == wtag("del") or tag == wtag("moveFrom"):
                if self.tracked_changes == "all":
                    parts.append("{-")
                    self._render_children(child, parts)
                    parts.append("-}")
                continue
            if tag in (wtag("smartTag"), wtag("sdt"), wtag("sdtContent"), wtag("customXml")):
                self._render_children(child, parts)
                continue
            if tag == wtag("r"):
                self._render_run(child, parts)

    def _render_run(self, run: Any, parts: list[str]) -> None:
        for child in run:
            if not is_element(child):
                continue
            tag = child.tag
            if tag == wtag("rPr"):
                continue
            if tag == wtag("fldChar"):
                kind = (wattr(child, "fldCharType") or "").lower()
                if kind == "begin":
                    self._field_state.append({"instr": "", "phase": "instr"})
                elif kind == "separate" and self._field_state:
                    self._field_state[-1]["phase"] = "result"
                elif kind == "end" and self._field_state:
                    state = self._field_state.pop()
                    parts.append(self._emit_field(state.get("instr", "")))
                continue
            if tag == wtag("instrText"):
                if self._field_state:
                    self._field_state[-1]["instr"] += child.text or ""
                continue
            if self._field_state:
                # Cached field result: placeholders replace the displayed value.
                continue
            if tag == wtag("t") or tag == wtag("delText"):
                parts.append(child.text or "")
            elif tag == wtag("tab"):
                parts.append(" ")
            elif tag == wtag("br"):
                kind = wattr(child, "type")
                if kind == "page":
                    parts.append(" {{PAGE_BREAK}} ")
                else:
                    parts.append(" ")
            elif tag == wtag("noBreakHyphen"):
                parts.append("-")
            elif tag == wtag("drawing") or tag == wtag("pict"):
                # Text boxes inside headers/footers still contribute their text.
                for txbx in child.iter(wtag("txbxContent")):
                    for p in txbx.iter(wtag("p")):
                        line = self._render_paragraph(p).strip()
                        if line:
                            parts.append(f" {line} ")


def render_header_footer_part(
    opened: OpenedDocx,
    part_name: str,
    *,
    tracked_changes: str = "final",
) -> HeaderFooterContent:
    """Render one ``word/headerN.xml`` or ``word/footerN.xml`` part."""

    return _PartRenderer(opened, part_name, tracked_changes).render()


def _resolve_sections_headers_footers(
    opened: OpenedDocx,
    *,
    tracked_changes: str = "final",
) -> tuple[list[dict[str, Any]], list[set[str]], list[set[str]]]:
    from .body import split_sections

    sections = split_sections(opened.document_root())
    part_cache: dict[str, HeaderFooterContent] = {}

    def content_for(part_name: str) -> HeaderFooterContent:
        if part_name not in part_cache:
            part_cache[part_name] = render_header_footer_part(
                opened, part_name, tracked_changes=tracked_changes
            )
        return part_cache[part_name]

    previous: dict[str, dict[str, HeaderFooterInfo]] = {
        "headers": {},
        "footers": {},
    }
    result: list[dict[str, Any]] = []
    explicit_header_parts: list[set[str]] = []
    explicit_footer_parts: list[set[str]] = []

    for section in sections:
        explicit_headers, explicit_footers = collect_header_footer_refs(opened, section.sect_pr)
        explicit_header_parts.append(set(explicit_headers.values()))
        explicit_footer_parts.append(set(explicit_footers.values()))
        entry: dict[str, Any] = {
            "index": section.index,
            "title_page": section.title_page,
            "headers": {},
            "footers": {},
        }
        for kind in HEADER_FOOTER_TYPES:
            for group, explicit in (
                ("headers", explicit_headers),
                ("footers", explicit_footers),
            ):
                part = explicit.get(kind)
                if part is not None:
                    content = content_for(part)
                    info = HeaderFooterInfo(
                        type=kind,
                        present=True,
                        linked_to_previous=False,
                        part=part,
                        text=content.text,
                        fields=list(content.fields),
                    )
                elif section.index > 1:
                    inherited = previous[group].get(kind)
                    if inherited is not None and inherited.present:
                        info = HeaderFooterInfo(
                            type=kind,
                            present=True,
                            linked_to_previous=True,
                            part=inherited.part,
                            text=inherited.text,
                            fields=list(inherited.fields),
                        )
                    else:
                        info = HeaderFooterInfo(
                            type=kind,
                            present=False,
                            linked_to_previous=True,
                            part=None,
                            text=None,
                            fields=[],
                        )
                else:
                    info = HeaderFooterInfo(
                        type=kind,
                        present=False,
                        linked_to_previous=False,
                        part=None,
                        text=None,
                        fields=[],
                    )
                entry[group][kind] = info.to_dict()
                previous[group][kind] = info
        result.append(entry)
    return result, explicit_header_parts, explicit_footer_parts


def build_sections_headers_footers(
    opened: OpenedDocx,
    *,
    tracked_changes: str = "final",
) -> list[dict[str, Any]]:
    """Return per-section header/footer metadata with inheritance resolved."""

    sections, _, _ = _resolve_sections_headers_footers(
        opened, tracked_changes=tracked_changes
    )
    return sections


def count_header_footer_parts(opened: OpenedDocx) -> tuple[int, int]:
    """Count distinct header and footer parts referenced by the document."""

    from .body import split_sections

    header_parts: set[str] = set()
    footer_parts: set[str] = set()
    for section in split_sections(opened.document_root()):
        headers, footers = collect_header_footer_refs(opened, section.sect_pr)
        header_parts.update(headers.values())
        footer_parts.update(footers.values())
    return len(header_parts), len(footer_parts)
