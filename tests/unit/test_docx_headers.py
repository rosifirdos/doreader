"""Unit tests for DOCX header/footer rendering and inheritance (FR-44)."""

from __future__ import annotations

from typing import Any

import pytest
from doreader.docx.headers import (
    HEADER_FOOTER_TYPES,
    build_sections_headers_footers,
    collect_header_footer_refs,
    count_header_footer_parts,
    field_placeholder,
    render_header_footer_part,
)
from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _xml(body: str) -> Any:
    return etree.fromstring(f'<w:root xmlns:w="{W}" xmlns:r="{R}">{body}</w:root>')


def _p(inner: str) -> str:
    return f"<w:p>{inner}</w:p>"


def _r(inner: str) -> str:
    return f"<w:r>{inner}</w:r>"


def _text(value: str) -> str:
    return f"<w:t>{value}</w:t>"


class FakeOpened:
    def __init__(
        self,
        parts: dict[str, Any],
        rels: dict[str, str] | None = None,
        document_root: Any | None = None,
    ) -> None:
        self.parts = parts
        self.rels = rels or {}
        self._document_root = document_root

    def read_xml(self, name: str) -> Any | None:
        return self.parts.get(name)

    def relationship_target(self, part_name: str, rel_id: str | None) -> str | None:
        return self.rels.get(rel_id or "")

    def document_root(self) -> Any:
        return self._document_root


# ---------------------------------------------------------------------------
# field_placeholder
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("instr", "expected"),
    [
        (None, ("{{FIELD}}", "FIELD")),
        ("", ("{{FIELD}}", "FIELD")),
        ("   ", ("{{FIELD}}", "FIELD")),
        ("PAGE", ("{{PAGE}}", "PAGE")),
        ("  page  \\* MERGEFORMAT ", ("{{PAGE}}", "PAGE")),
        ("NUMPAGES", ("{{NUMPAGES}}", "NUMPAGES")),
        ("= 1 + 2", ("{{FORMULA}}", "FORMULA")),
        ("DATE \\@ yyyy", ("{{DATE}}", "DATE")),
    ],
)
def test_field_placeholder(instr, expected):
    assert field_placeholder(instr) == expected


# ---------------------------------------------------------------------------
# _PartRenderer through render_header_footer_part
# ---------------------------------------------------------------------------


def test_render_missing_part_returns_empty():
    opened = FakeOpened({})
    content = render_header_footer_part(opened, "word/header1.xml")
    assert content.text == ""
    assert content.fields == []


def test_render_paragraphs_fields_and_whitespace_trimming():
    root = _xml(
        _p(_r(_text("  ")))
        + _p(_r(_text("Halaman ")) + '<w:fldSimple w:instr=" PAGE "/>')
        + _p(_r(_text("dari ")) + '<w:fldSimple w:instr=" NUMPAGES "/>')
        + _p(_r(_text("  ")))
    )
    opened = FakeOpened({"word/footer1.xml": root})
    content = render_header_footer_part(opened, "word/footer1.xml")
    assert content.text == "Halaman {{PAGE}}\ndari {{NUMPAGES}}"
    assert content.fields == ["PAGE", "NUMPAGES"]


def test_render_complex_field_and_duplicate_fields():
    root = _xml(
        _p(
            _r('<w:fldChar w:fldCharType="begin"/>')
            + _r('<w:instrText xml:space="preserve"> PAGE </w:instrText>')
            + _r('<w:fldChar w:fldCharType="separate"/>')
            + _r(_text("1"))
            + _r('<w:fldChar w:fldCharType="end"/>')
            + _r(_text(" / "))
            + _r('<w:fldChar w:fldCharType="begin"/>')
            + _r('<w:instrText>= 2 + 2</w:instrText>')
            + _r('<w:fldChar w:fldCharType="separate"/>')
            + _r(_text("4"))
            + _r('<w:fldChar w:fldCharType="end"/>')
        )
        + _p(
            _r('<w:fldChar w:fldCharType="begin"/>')
            + _r('<w:instrText>NUMPAGES</w:instrText>')
            + _r('<w:fldChar w:fldCharType="end"/>')
        )
    )
    opened = FakeOpened({"word/header1.xml": root})
    content = render_header_footer_part(opened, "word/header1.xml")
    assert content.text == "{{PAGE}} / {{FORMULA}}\n{{NUMPAGES}}"
    assert content.fields == ["PAGE", "FORMULA", "NUMPAGES"]


def test_render_run_breaks_symbols_and_textbox():
    root = _xml(
        _p(
            _r(
                _text("A")
                + "<w:tab/>"
                + _text("B")
                + '<w:br w:type="page"/>'
                + _text("C")
                + "<w:br/>"
                + "<w:noBreakHyphen/>"
                + _text("D")
            )
        )
        + _p(
            _r(
                "<w:drawing><w:txbxContent>"
                + _p(_r(_text("Teks kotak")))
                + "</w:txbxContent></w:drawing>"
            )
        )
        + _p(
            _r(
                "<w:pict><w:txbxContent>"
                + _p(_r(_text("Kotak pict")))
                + "</w:txbxContent></w:pict>"
            )
        )
    )
    opened = FakeOpened({"word/header2.xml": root})
    content = render_header_footer_part(opened, "word/header2.xml")
    assert "A B" in content.text
    assert "{{PAGE_BREAK}}" in content.text
    assert "-D" in content.text
    assert "Teks kotak" in content.text
    assert "Kotak pict" in content.text


def test_render_tracked_changes_final_and_all():
    body = _p(
        _r(_text("Awal "))
        + "<w:ins><w:r><w:t>sisip</w:t></w:r></w:ins>"
        + "<w:moveTo><w:r><w:t>pindah</w:t></w:r></w:moveTo>"
        + "<w:del><w:r><w:delText>hapus</w:delText></w:r></w:del>"
        + "<w:moveFrom><w:r><w:delText>keluar</w:delText></w:r></w:moveFrom>"
    )
    opened = FakeOpened({"word/header1.xml": _xml(body)})
    final = render_header_footer_part(opened, "word/header1.xml", tracked_changes="final")
    assert final.text == "Awal sisippindah"
    assert "hapus" not in final.text
    all_changes = render_header_footer_part(opened, "word/header1.xml", tracked_changes="all")
    assert "{-hapus-}" in all_changes.text
    assert "{-keluar-}" in all_changes.text


def test_render_hyperlinks_containers_and_ignored_nodes():
    root = _xml(
        _p(
            _p_inner_pr()
            + "<w:hyperlink><w:r><w:t>tautan</w:t></w:r></w:hyperlink>"
            + "<w:smartTag><w:r><w:t> cerdas</w:t></w:r></w:smartTag>"
            + "<w:sdt><w:sdtContent><w:r><w:t> sdt</w:t></w:r></w:sdtContent></w:sdt>"
            + "<w:customXml><w:r><w:t> xml</w:t></w:r></w:customXml>"
            + _r("<w:rPr/><w:t> akhir</w:t>")
            + "<!-- komentar -->"
        )
    )
    opened = FakeOpened({"word/header1.xml": root})
    content = render_header_footer_part(opened, "word/header1.xml")
    assert content.text == "tautan cerdas sdt xml akhir"


def _p_inner_pr() -> str:
    return "<w:pPr/>"


def test_render_table_in_header_and_container_blocks():
    root = _xml(
        "<w:sdt><w:sdtContent>"
        + _p(_r(_text("Judul header")))
        + "</w:sdtContent></w:sdt>"
        + "<w:tbl>"
        + "<w:tr><w:tc>" + _p(_r(_text("Kolom A"))) + "</w:tc>"
        + "<w:tc>" + _p(_r(_text("Kolom | B"))) + "</w:tc></w:tr>"
        + "<w:tr><w:tc>" + _p(_r(_text("1"))) + "</w:tc></w:tr>"
        + "</w:tbl>"
        + "<w:tbl></w:tbl>"
    )
    opened = FakeOpened({"word/header1.xml": root})
    content = render_header_footer_part(opened, "word/header1.xml")
    lines = content.text.splitlines()
    assert lines[0] == "Judul header"
    assert lines[1] == "| Kolom A | Kolom \\| B |"
    assert lines[2] == "| --- | --- |"
    assert lines[3] == "| 1 |  |"


# ---------------------------------------------------------------------------
# Section resolution, inheritance and counting
# ---------------------------------------------------------------------------


def _document_with_two_sections() -> Any:
    return _xml(
        f"<w:body>{_p('')}"
        + '<w:p><w:pPr><w:sectPr><w:headerReference w:type="default" r:id="rId1"/>'
        + '<w:footerReference w:type="default" r:id="rId2"/></w:sectPr></w:pPr></w:p>'
        + f"{_p('')}"
        + '<w:sectPr><w:titlePg/>'
        + '<w:headerReference w:type="default" r:id="rId3"/>'
        + "</w:sectPr></w:body>"
    )


def test_collect_header_footer_refs_without_sectpr():
    opened = FakeOpened({})
    assert collect_header_footer_refs(opened, None) == ({}, {})


def test_collect_header_footer_refs_defaults_and_missing_targets():
    root = _xml(
        "<w:sectPr>"
        '<w:headerReference r:id="rId1"/>'
        '<w:headerReference w:type="first" r:id="rIdMissing"/>'
        '<w:footerReference w:type="even" r:id="rId2"/>'
        "</w:sectPr>"
    )
    opened = FakeOpened({}, rels={"rId1": "word/header1.xml", "rId2": "word/footer2.xml"})
    headers, footers = collect_header_footer_refs(opened, root[0])
    assert headers == {"default": "word/header1.xml"}
    assert footers == {"even": "word/footer2.xml"}


def test_section_inheritance_placeholders_and_counts():
    header1 = _xml(
        _p(_r(_text("Header Satu ")) + '<w:fldSimple w:instr=" PAGE "/>')
    )
    footer1 = _xml(_p(_r(_text("Footer Satu ")) + '<w:fldSimple w:instr=" NUMPAGES "/>'))
    header3 = _xml(_p(_r(_text("Header Dua"))))
    document = _document_with_two_sections()
    opened = FakeOpened(
        parts={
            "word/header1.xml": header1,
            "word/footer1.xml": footer1,
            "word/header2.xml": header3,
        },
        rels={
            "rId1": "word/header1.xml",
            "rId2": "word/footer1.xml",
            "rId3": "word/header2.xml",
        },
        document_root=document,
    )

    sections = build_sections_headers_footers(opened)
    assert len(sections) == 2
    first, second = sections
    assert first["index"] == 1
    assert first["headers"]["default"]["present"] is True
    assert first["headers"]["default"]["text"] == "Header Satu {{PAGE}}"
    assert first["headers"]["default"]["fields"] == ["PAGE"]
    assert first["headers"]["first"]["present"] is False
    assert first["headers"]["first"]["linked_to_previous"] is False
    assert first["footers"]["default"]["present"] is True
    assert first["footers"]["default"]["fields"] == ["NUMPAGES"]

    assert second["index"] == 2
    assert second["title_page"] is True
    assert second["headers"]["default"]["part"] == "word/header2.xml"
    assert second["headers"]["default"]["linked_to_previous"] is False
    assert second["headers"]["first"]["present"] is False
    assert second["headers"]["first"]["linked_to_previous"] is True
    # Footer in section 2 inherits section 1's part and content.
    assert second["footers"]["default"]["present"] is True
    assert second["footers"]["default"]["linked_to_previous"] is True
    assert second["footers"]["default"]["text"] == "Footer Satu {{NUMPAGES}}"

    assert set(first["headers"]) == set(HEADER_FOOTER_TYPES)
    assert count_header_footer_parts(opened) == (2, 1)


def test_section_without_any_previous_header_is_not_present():
    # Two sections; only the second references a header.
    document = _xml(
        "<w:body>"
        "<w:p><w:pPr><w:sectPr/></w:pPr></w:p>"
        "<w:p/><w:sectPr/>"
        "</w:body>"
    )
    opened = FakeOpened(parts={}, rels={}, document_root=document)
    sections = build_sections_headers_footers(opened)
    assert len(sections) == 2
    for section in sections:
        assert section["headers"]["default"]["present"] is False
    assert sections[1]["headers"]["default"]["linked_to_previous"] is True
    assert sections[1]["headers"]["default"]["part"] is None
    assert sections[1]["headers"]["default"]["text"] is None
    assert count_header_footer_parts(opened) == (0, 0)
