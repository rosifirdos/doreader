"""Unit tests for PDF metadata helpers (FR-16)."""

from __future__ import annotations

import pytest
from doreader.pdf.metadata import (
    extract_xmp_fields,
    page_format_label,
    page_size_dict,
    parse_pdf_date,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("D:20260115103000+07'00'", "2026-01-15T10:30:00+07:00"),
        ("D:20260220120000Z", "2026-02-20T12:00:00+00:00"),
        ("D:20260115103000", "2026-01-15T10:30:00"),
        ("20260115", "2026-01-15T00:00:00"),
        ("D:2026", "2026-01-01T00:00:00"),
        ("D:20260115103000-05'30'", "2026-01-15T10:30:00-05:30"),
        ("", None),
        (None, None),
        ("bukan tanggal", None),
        ("D:20261301120000", None),
        ("D:20260230120000", None),
    ],
)
def test_parse_pdf_date(raw, expected):
    assert parse_pdf_date(raw) == expected


def test_page_size_a4_portrait_and_landscape():
    portrait = page_size_dict(595.28, 841.89)
    assert portrait["label"] == "A4"
    assert portrait["orientation"] == "portrait"
    assert portrait["width_pt"] == 595.28
    assert portrait["height_pt"] == 841.89
    assert portrait["width_mm"] == 210.0
    assert portrait["height_mm"] == 297.0

    landscape = page_size_dict(841.89, 595.28)
    assert landscape["label"] == "A4"
    assert landscape["orientation"] == "landscape"


def test_page_size_other_formats_and_unknown():
    assert page_format_label(612.0, 792.0) == "Letter"
    assert page_format_label(612.0, 1008.0) == "Legal"
    assert page_format_label(500.0, 500.0) is None
    size = page_size_dict(500.0, 500.0)
    assert size["label"] is None
    assert size["orientation"] == "portrait"


XMP_SAMPLE = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:pdf="http://ns.adobe.com/pdf/1.3/">
   <dc:title><rdf:Alt><rdf:li xml:lang="x-default">Judul XMP</rdf:li></rdf:Alt></dc:title>
   <dc:creator><rdf:Seq><rdf:li>Penulis Satu</rdf:li>
     <rdf:li>Penulis Dua</rdf:li></rdf:Seq></dc:creator>
   <dc:description><rdf:Alt>
     <rdf:li xml:lang="x-default">Deskripsi XMP</rdf:li></rdf:Alt></dc:description>
   <dc:subject><rdf:Bag><rdf:li>kata</rdf:li><rdf:li>kunci</rdf:li></rdf:Bag></dc:subject>
   <pdf:Keywords>kata, kunci</pdf:Keywords>
   <xmp:CreatorTool>Alat XMP</xmp:CreatorTool>
   <xmp:CreateDate>2026-01-15T10:30:00+07:00</xmp:CreateDate>
   <xmp:ModifyDate>2026-02-20T12:00:00Z</xmp:ModifyDate>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""


def test_extract_xmp_fields_common_properties():
    fields = extract_xmp_fields(XMP_SAMPLE)
    assert fields["title"] == "Judul XMP"
    assert fields["author"] == "Penulis Satu Penulis Dua"
    assert fields["subject"] == "Deskripsi XMP"
    assert fields["keywords"] in {"kata kunci", "kata, kunci"}
    assert fields["creator_tool"] == "Alat XMP"
    assert fields["create_date"] == "2026-01-15T10:30:00+07:00"
    assert fields["modify_date"] == "2026-02-20T12:00:00Z"


def test_extract_xmp_fields_never_raises_on_invalid_xml():
    assert extract_xmp_fields("<x:xmpmeta><rusak>") == {}
    assert extract_xmp_fields("") == {}
    assert extract_xmp_fields(None) == {}


def test_extract_xmp_fields_ignores_unknown_elements():
    xmp = '<x:xmpmeta xmlns:x="adobe:ns:meta/"><x:Label>abaikan</x:Label></x:xmpmeta>'
    assert extract_xmp_fields(xmp) == {}
