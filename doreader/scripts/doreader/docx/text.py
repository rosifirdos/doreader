"""DOCX ordered body extraction: headings, lists, links, formatting, notes, comments."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..detect import Detection
from ..detect import Detection as _Detection  # noqa: F401
from ..pdf.common import with_markdown_notices
from ..result import CommandOutput, UsageError
from ..util.text import truncate_text
from ..util.unicode_norm import normalize_text
from .body import ListInfo, heading_level, list_info, split_sections
from .common import (
    OpenedDocx,
    is_element,
    open_docx,
    rattr,
    wattr,
    wtag,
)
from .headers import (
    build_sections_headers_footers,
    field_placeholder,
)
from .images import (
    DocxImageCollector,
    drawing_kind,
    extract_drawing_alt,
    object_marker,
)
from .notes import (
    CommentEntry,
    NoteEntry,
    comment_date_display,
    parse_comments,
    parse_endnotes,
    parse_footnotes,
)
from .tables import DocxTable, TableCollector, render_table_markdown

PAGE_BREAK_SENTINEL = "\ue000PAGE_BREAK\ue000"
PAGE_BREAK_MARKER = "<!-- page break -->"
_HSPACE_RE = re.compile(r"[ ]{2,}")


def _toggle(node: Any | None) -> bool | None:
    if node is None:
        return None
    val = (wattr(node, "val") or "").lower()
    if val in ("0", "false", "off"):
        return False
    return True


def _wrap_format(text: str, bold: bool, italic: bool) -> str:
    if not text or (not bold and not italic):
        return text
    stripped = text.strip()
    if not stripped:
        return text
    leading_len = len(text) - len(text.lstrip())
    trailing_len = len(text) - len(text.rstrip())
    leading = text[:leading_len]
    trailing = text[len(text) - trailing_len :] if trailing_len else ""
    marker = "***" if bold and italic else "**" if bold else "*"
    return f"{leading}{marker}{stripped}{marker}{trailing}"


@dataclass
class _InlineState:
    parts: list[str] = field(default_factory=list)
    extras: list[str] = field(default_factory=list)
    field_stack: list[dict[str, Any]] = field(default_factory=list)
    comment_ids: list[str] = field(default_factory=list)


@dataclass
class DocxRenderResult:
    text: str
    sections: int
    tables: list[DocxTable]
    headers_footers: list[dict[str, Any]]
    comments: list[dict[str, Any]]
    footnotes: list[dict[str, Any]]
    endnotes: list[dict[str, Any]]
    counts: dict[str, int] = field(default_factory=dict)


class DocxRenderer:
    """Render a DOCX package to Markdown-like text in document order."""

    def __init__(
        self,
        opened: OpenedDocx,
        *,
        tracked_changes: str = "final",
        table_mode: str = "inline",
        image_collector: DocxImageCollector | None = None,
    ) -> None:
        self.opened = opened
        self.tracked_changes = tracked_changes
        self.table_mode = table_mode
        self.image_collector = image_collector
        self.collector = TableCollector(tracked_changes=tracked_changes)
        self.footnotes: dict[str, NoteEntry] = parse_footnotes(opened)
        self.endnotes: dict[str, NoteEntry] = parse_endnotes(opened)
        self.comment_entries: list[CommentEntry] = parse_comments(opened)
        self.comment_by_id = {entry.id: entry for entry in self.comment_entries}
        self.footnote_numbers: dict[str, int] = {}
        self.endnote_numbers: dict[str, int] = {}
        self.referenced_footnotes: list[tuple[int, str]] = []
        self.referenced_endnotes: list[tuple[int, str]] = []
        self.comment_anchors: dict[str, dict[str, Any]] = {}
        self.comment_candidates: dict[str, dict[str, Any]] = {}
        self.rendered_comment_ids: set[str] = set()
        self.list_counters: dict[str, dict[int, int]] = {}
        self.body_paragraphs = 0

    # -- inline rendering -------------------------------------------------

    def _field_placeholder(self, instr: str | None) -> str:
        placeholder, _ = field_placeholder(instr)
        return placeholder

    def _note_reference(self, note_id: str | None, kind: str) -> str:
        if note_id is None:
            return ""
        if kind == "footnote":
            if note_id not in self.footnote_numbers:
                number = len(self.footnote_numbers) + 1
                self.footnote_numbers[note_id] = number
                self.referenced_footnotes.append((number, note_id))
            return f"[^{self.footnote_numbers[note_id]}]"
        if note_id not in self.endnote_numbers:
            number = len(self.endnote_numbers) + 1
            self.endnote_numbers[note_id] = number
            self.referenced_endnotes.append((number, note_id))
        return f"[^endnote-{self.endnote_numbers[note_id]}]"

    def _record_comment(
        self,
        comment_id: str | None,
        state: _InlineState,
        *,
        section: int,
        anchor: int,
    ) -> None:
        if not comment_id:
            return
        candidate = {"section": section, "paragraph": anchor}
        self.comment_candidates.setdefault(comment_id, candidate)
        if comment_id not in self.comment_anchors:
            self.comment_anchors[comment_id] = candidate
        if comment_id not in state.comment_ids:
            state.comment_ids.append(comment_id)

    def _render_textbox(
        self,
        txbx: Any,
        state: _InlineState,
        *,
        section: int,
        anchor: int,
    ) -> None:
        blocks = self.render_container_blocks(
            txbx,
            section=section,
            anchor=anchor,
            count_paragraphs=False,
        )
        state.extras.extend(blocks)

    def _handle_drawing(
        self,
        node: Any,
        state: _InlineState,
        *,
        section: int,
        anchor: int,
    ) -> None:
        alt = extract_drawing_alt(node)
        if self.image_collector is not None:
            marker = self.image_collector.record_drawing(
                node,
                section=section,
                anchor=anchor,
                cell_path=[],
                table_index=None,
                scan_textboxes=False,
            )
            if marker:
                state.parts.append(marker)
        else:
            kind = drawing_kind(node)
            if kind in ("ole", "chart", "smartart"):
                marker = object_marker(kind, alt)
                if marker:
                    state.parts.append(marker)
            elif kind == "image":
                state.parts.append(f"[Gambar: {alt}]" if alt else "[Gambar]")
        for txbx in node.iter(wtag("txbxContent")):
            self._render_textbox(txbx, state, section=section, anchor=anchor)

    def _run_format(self, run: Any) -> tuple[bool, bool]:
        rpr = run.find(wtag("rPr"))
        if rpr is None:
            return False, False
        bold = _toggle(rpr.find(wtag("b")))
        italic = _toggle(rpr.find(wtag("i")))
        return bool(bold), bool(italic)

    def _render_run(
        self,
        run: Any,
        state: _InlineState,
        *,
        section: int,
        anchor: int,
    ) -> None:
        bold, italic = self._run_format(run)
        buffer: list[str] = []

        def flush() -> None:
            if buffer:
                text = "".join(buffer)
                state.parts.append(_wrap_format(text, bold, italic))
                buffer.clear()

        for child in run:
            if not is_element(child):
                continue
            tag = child.tag
            if tag == wtag("rPr"):
                continue
            if tag == wtag("fldChar"):
                kind = (wattr(child, "fldCharType") or "").lower()
                if kind == "begin":
                    flush()
                    state.field_stack.append({"instr": "", "phase": "instr"})
                elif kind == "separate" and state.field_stack:
                    state.field_stack[-1]["phase"] = "result"
                elif kind == "end" and state.field_stack:
                    field = state.field_stack.pop()
                    flush()
                    state.parts.append(self._field_placeholder(field.get("instr", "")))
                continue
            if tag == wtag("instrText"):
                if state.field_stack:
                    state.field_stack[-1]["instr"] += child.text or ""
                continue
            if state.field_stack:
                # Cached field result is replaced by the placeholder on ``end``.
                continue
            if tag in (wtag("t"), wtag("delText")):
                buffer.append(child.text or "")
            elif tag == wtag("tab"):
                buffer.append(" ")
            elif tag in (wtag("br"), wtag("cr")):
                kind = (wattr(child, "type") or "").lower()
                if kind == "page":
                    flush()
                    state.parts.append(PAGE_BREAK_SENTINEL)
                else:
                    buffer.append(" ")
            elif tag == wtag("noBreakHyphen"):
                buffer.append("-")
            elif tag == wtag("footnoteReference"):
                flush()
                state.parts.append(
                    self._note_reference(wattr(child, "id"), "footnote")
                )
            elif tag == wtag("endnoteReference"):
                flush()
                state.parts.append(self._note_reference(wattr(child, "id"), "endnote"))
            elif tag == wtag("commentReference"):
                flush()
                self._record_comment(
                    wattr(child, "id"), state, section=section, anchor=anchor
                )
            elif tag in (wtag("drawing"), wtag("pict"), wtag("object")):
                flush()
                self._handle_drawing(child, state, section=section, anchor=anchor)
            elif tag in (wtag("txbxContent"),):
                flush()
                self._render_textbox(child, state, section=section, anchor=anchor)
        flush()

    def _collect_inline(
        self,
        parent: Any,
        state: _InlineState,
        *,
        section: int,
        anchor: int,
    ) -> None:
        for child in parent:
            if not is_element(child):
                continue
            tag = child.tag
            if tag in (
                wtag("pPr"),
                wtag("rPr"),
                wtag("bookmarkStart"),
                wtag("bookmarkEnd"),
                wtag("proofErr"),
                wtag("commentRangeEnd"),
            ):
                continue
            if tag == wtag("commentRangeStart"):
                self._record_comment(
                    wattr(child, "id"), state, section=section, anchor=anchor
                )
                continue
            if tag == wtag("r"):
                self._render_run(child, state, section=section, anchor=anchor)
                continue
            if tag == wtag("hyperlink"):
                before = len(state.parts)
                self._collect_inline(child, state, section=section, anchor=anchor)
                inner = "".join(state.parts[before:])
                del state.parts[before:]
                if inner.strip():
                    rid = rattr(child, "id")
                    target = (
                        self.opened.relationship_target("word/document.xml", rid)
                        if rid
                        else None
                    )
                    anchor_target = wattr(child, "anchor")
                    url = target or (f"#{anchor_target}" if anchor_target else "")
                    if url:
                        state.parts.append(f"[{inner.strip()}]({url})")
                    else:
                        state.parts.append(inner)
                continue
            if tag in (wtag("ins"), wtag("moveTo")):
                if self.tracked_changes == "all":
                    state.parts.append("{+")
                    self._collect_inline(child, state, section=section, anchor=anchor)
                    state.parts.append("+}")
                else:
                    self._collect_inline(child, state, section=section, anchor=anchor)
                continue
            if tag in (wtag("del"), wtag("moveFrom")):
                if self.tracked_changes == "all":
                    state.parts.append("{-")
                    self._collect_inline(child, state, section=section, anchor=anchor)
                    state.parts.append("-}")
                continue
            if tag == wtag("fldSimple"):
                state.parts.append(self._field_placeholder(wattr(child, "instr")))
                continue
            if tag == wtag("commentReference"):
                self._record_comment(
                    wattr(child, "id"), state, section=section, anchor=anchor
                )
                continue
            if tag in (wtag("footnoteReference"), wtag("endnoteReference")):
                kind = "footnote" if tag == wtag("footnoteReference") else "endnote"
                state.parts.append(self._note_reference(wattr(child, "id"), kind))
                continue
            if tag in (wtag("txbxContent"),):
                self._render_textbox(child, state, section=section, anchor=anchor)
                continue
            if tag in (wtag("smartTag"), wtag("sdt"), wtag("sdtContent"), wtag("customXml")):
                self._collect_inline(child, state, section=section, anchor=anchor)
                continue
            if tag in (wtag("oMath"), wtag("oMathPara")):
                continue

    def _render_inline_text(
        self,
        element: Any,
        *,
        section: int,
        anchor: int,
    ) -> str:
        state = _InlineState()
        self._collect_inline(element, state, section=section, anchor=anchor)
        text = normalize_text("".join(state.parts))
        return _HSPACE_RE.sub(" ", text).strip()

    # -- paragraph & table blocks ----------------------------------------

    def _list_prefix(self, info: ListInfo) -> str:
        indent = "  " * info.ilvl
        if not info.ordered:
            return f"{indent}- "
        key = info.num_id or info.style_id or "list"
        counters = self.list_counters.setdefault(key, {})
        for level in [level for level in counters if level > info.ilvl]:
            del counters[level]
        if info.ilvl in counters:
            counters[info.ilvl] += 1
        else:
            counters[info.ilvl] = info.start
        return f"{indent}{counters[info.ilvl]}. "

    def _comment_blocks(self, comment_ids: list[str]) -> list[str]:
        blocks: list[str] = []
        for comment_id in comment_ids:
            if comment_id in self.rendered_comment_ids:
                continue
            entry = self.comment_by_id.get(comment_id)
            if entry is None:
                continue
            self.rendered_comment_ids.add(comment_id)
            author = entry.author or "Tanpa nama"
            date = comment_date_display(entry.date)
            blocks.append(f"Komentar ({author}, {date}): {entry.text}")
        return blocks

    def render_paragraph(
        self,
        paragraph: Any,
        *,
        section: int,
        anchor: int,
    ) -> list[str]:
        state = _InlineState()
        self._collect_inline(paragraph, state, section=section, anchor=anchor)
        raw = normalize_text("".join(state.parts))
        raw = _HSPACE_RE.sub(" ", raw)
        level = heading_level(paragraph, self.opened.styles)
        list_para = list_info(paragraph, self.opened.styles, self.opened.numbering)
        segments = raw.split(PAGE_BREAK_SENTINEL)
        nonempty = [segment.strip() for segment in segments if segment.strip()]
        blocks: list[str] = []
        if not nonempty and not state.extras and PAGE_BREAK_SENTINEL not in raw:
            blocks.extend(self._comment_blocks(state.comment_ids))
            return blocks
        if level is not None:
            prefix = f"{'#' * level} "
        elif list_para is not None and nonempty:
            prefix = self._list_prefix(list_para)
        else:
            prefix = ""
        first_content = True
        for index, segment in enumerate(segments):
            if index > 0:
                blocks.append(PAGE_BREAK_MARKER)
            text = segment.strip()
            if not text:
                continue
            if first_content:
                blocks.append(prefix + text)
                first_content = False
            else:
                blocks.append(text)
        if state.extras:
            if blocks and not any(block.startswith("![") for block in blocks):
                blocks.extend(state.extras)
            else:
                blocks.extend(state.extras)
        blocks.extend(self._comment_blocks(state.comment_ids))
        return blocks

    def render_container_blocks(
        self,
        container: Any,
        *,
        section: int,
        anchor: int,
        count_paragraphs: bool,
    ) -> list[str]:
        blocks: list[str] = []
        for child in container:
            if not is_element(child):
                continue
            tag = child.tag
            if tag == wtag("p"):
                blocks.extend(
                    self.render_paragraph(child, section=section, anchor=anchor)
                )
            elif tag == wtag("tbl"):
                table = self.collector.extract_table(
                    child,
                    section=section,
                    paragraph=anchor,
                )
                if self.image_collector is not None:
                    self.image_collector.record_table(
                        child, section=section, paragraph=anchor
                    )
                blocks.extend(self._render_table_blocks(table))
            elif tag in (wtag("sdt"), wtag("sdtContent"), wtag("customXml")):
                blocks.extend(
                    self.render_container_blocks(
                        child,
                        section=section,
                        anchor=anchor,
                        count_paragraphs=count_paragraphs,
                    )
                )
        return blocks

    def _nested_tables(self, table: DocxTable) -> list[DocxTable]:
        return [
            candidate
            for candidate in self.collector.tables
            if candidate.parent == table.index
        ]

    def _render_table_blocks(self, table: DocxTable) -> list[str]:
        blocks: list[str] = []
        if self.table_mode == "reference":
            blocks.append(f"[Tabel {table.index} → tables/{table.file}]")
        else:
            blocks.append(render_table_markdown(table))
        for nested in self._nested_tables(table):
            blocks.extend(self._render_table_blocks(nested))
        if self.image_collector is not None:
            blocks.extend(self.image_collector.markers_for_table(table.index))
        return blocks

    def _header_footer_blocks(
        self, section_entry: dict[str, Any], group: str, tag: str
    ) -> list[str]:
        blocks: list[str] = []
        group_data = section_entry.get(group) or {}
        for kind in ("default", "first", "even"):
            info = group_data.get(kind) or {}
            text = normalize_text(info.get("text") or "").strip()
            if not info.get("present") or not text:
                continue
            blocks.append(f"<!-- {tag}: {kind} -->\n{text}\n<!-- /{tag} -->")
        return blocks

    # -- document rendering ----------------------------------------------

    def render(self) -> DocxRenderResult:
        sections = split_sections(self.opened.document_root())
        header_footer_state = build_sections_headers_footers(
            self.opened, tracked_changes=self.tracked_changes
        )
        blocks: list[str] = []
        for section in sections:
            hf_entry = (
                header_footer_state[section.index - 1]
                if section.index - 1 < len(header_footer_state)
                else {"headers": {}, "footers": {}}
            )
            blocks.append(f"<!-- section: {section.index} -->")
            blocks.extend(self._header_footer_blocks(hf_entry, "headers", "header"))
            for block in section.blocks:
                if block.tag == wtag("p"):
                    self.body_paragraphs += 1
                    blocks.extend(
                        self.render_paragraph(
                            block,
                            section=section.index,
                            anchor=self.body_paragraphs,
                        )
                    )
                elif block.tag == wtag("tbl"):
                    table = self.collector.extract_table(
                        block,
                        section=section.index,
                        paragraph=self.body_paragraphs,
                    )
                    if self.image_collector is not None:
                        self.image_collector.record_table(
                            block,
                            section=section.index,
                            paragraph=self.body_paragraphs,
                        )
                    blocks.extend(self._render_table_blocks(table))
            blocks.extend(self._header_footer_blocks(hf_entry, "footers", "footer"))

        footnotes_out: list[dict[str, Any]] = []
        for number, note_id in self.referenced_footnotes:
            entry = self.footnotes.get(note_id)
            text = entry.text if entry is not None else ""
            footnotes_out.append(
                {"number": number, "id": note_id, "text": text}
            )
            if text:
                blocks.append(f"Footnote [^{number}]: {text}")
            else:
                blocks.append(f"Footnote [^{number}]")
        endnotes_out: list[dict[str, Any]] = []
        for number, note_id in self.referenced_endnotes:
            entry = self.endnotes.get(note_id)
            text = entry.text if entry is not None else ""
            endnotes_out.append(
                {"number": number, "id": note_id, "text": text}
            )
            if text:
                blocks.append(f"Endnote [^endnote-{number}]: {text}")
            else:
                blocks.append(f"Endnote [^endnote-{number}]")

        comment_out: list[dict[str, Any]] = []
        for entry in self.comment_entries:
            anchor = self.comment_anchors.get(entry.id) or self.comment_candidates.get(
                entry.id
            )
            comment_out.append(
                {
                    "id": entry.id,
                    "author": entry.author,
                    "date": entry.date,
                    "date_display": comment_date_display(entry.date),
                    "initials": entry.initials,
                    "text": entry.text,
                    "anchor": dict(anchor) if anchor is not None else None,
                }
            )

        text = "\n\n".join(block for block in blocks if block is not None)
        if text:
            text += "\n"
        return DocxRenderResult(
            text=text,
            sections=len(sections),
            tables=self.collector.tables,
            headers_footers=header_footer_state,
            comments=comment_out,
            footnotes=footnotes_out,
            endnotes=endnotes_out,
            counts={
                "sections": len(sections),
                "tables": len(self.collector.tables),
                "footnotes": len(footnotes_out),
                "endnotes": len(endnotes_out),
                "comments": len(comment_out),
            },
        )


def render_docx(
    opened: OpenedDocx,
    *,
    tracked_changes: str = "final",
    table_mode: str = "inline",
    image_collector: DocxImageCollector | None = None,
) -> DocxRenderResult:
    return DocxRenderer(
        opened,
        tracked_changes=tracked_changes,
        table_mode=table_mode,
        image_collector=image_collector,
    ).render()


def _unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def run_text_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    mode: str,
    max_chars: int,
    password: str | None,
    tracked_changes: str = "final",
) -> CommandOutput:
    """Handler for ``doreader text <file>`` (DOCX)."""

    del mode, password
    if max_chars < 1:
        raise UsageError(
            "--max-chars harus berupa bilangan bulat >= 1.",
            hint="Contoh: --max-chars 40000.",
            next=["doreader text --help"],
        )
    if pages_spec:
        raise UsageError(
            "Opsi --pages hanya berlaku untuk PDF; DOCX tidak memiliki nomor halaman tetap.",
            hint="Hapus --pages atau gunakan penanda section.",
            next=["doreader text --help"],
        )
    if tracked_changes not in ("final", "all"):
        raise UsageError(
            "--tracked-changes harus 'final' atau 'all'.",
            next=["doreader text --help"],
        )
    opened = open_docx(detection)
    try:
        result = render_docx(opened, tracked_changes=tracked_changes, table_mode="inline")
    finally:
        opened.close()

    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    next_steps: list[str] = []
    full_text = result.text
    truncated = len(full_text) > max_chars
    hint = ""
    if truncated:
        hint = (
            f"Naikkan --max-chars atau jalankan 'doreader read \"{detection.path}\" "
            "--format json' untuk membaca artefak lengkap."
        )
        warnings.append(
            f"Keluaran terpotong: menampilkan {max_chars} dari {len(full_text)} karakter."
        )
        _unique(next_steps, f'doreader text "{detection.path}" --max-chars {max_chars * 2}')
    limited = truncate_text(full_text, max_chars, hint=hint)
    data: dict[str, Any] = {
        "format": "docx",
        "tracked_changes": tracked_changes,
        "sections": result.sections,
        "truncated": truncated,
        "chars_total": len(full_text),
        "chars_returned": min(max_chars, len(full_text)),
        "text": limited.text,
        "headers_footers": result.headers_footers,
        "comments": result.comments,
        "footnotes": result.footnotes,
        "endnotes": result.endnotes,
        "tables": [
            {
                "index": table.index,
                "section": table.section,
                "paragraph": table.paragraph,
                "rows": table.rows,
                "cols": table.cols,
                "file": table.file,
                "header_row": table.header_row,
                "merged": bool(table.merged_cells),
            }
            for table in result.tables
        ],
    }
    return CommandOutput(
        data=data,
        markdown=with_markdown_notices(limited.text, warnings=warnings, next_steps=next_steps),
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )
