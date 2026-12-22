"""Integration tests: DOCX core (E5, FR-40..FR-48)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

GOLDEN_TABLE_1 = "Item,Nilai,Catatan\nGabungan,,X\nVertikal,10,A\n,20,B\n"
GOLDEN_TABLE_2 = "Induk,Nilai\nSel berisi tabel,[Tabel 3]\n"
GOLDEN_TABLE_3 = "Sub A,Sub B\n1,2\n"
GOLDEN_TABLES = [GOLDEN_TABLE_1, GOLDEN_TABLE_2, GOLDEN_TABLE_3]

MERGED_CELLS_1 = [
    {"row": 1, "col": 0, "rowspan": 1, "colspan": 2, "value": "Gabungan"},
    {"row": 2, "col": 0, "rowspan": 2, "colspan": 1, "value": "Vertikal"},
]


def _bundle_files(bundle: Path) -> dict[str, bytes]:
    return {
        path.relative_to(bundle).as_posix(): path.read_bytes()
        for path in sorted(bundle.rglob("*"))
        if path.is_file()
    }


def _assert_in_order(text: str, *needles: str) -> None:
    cursor = 0
    for needle in needles:
        index = text.find(needle, cursor)
        assert index != -1, f"Tidak ditemukan berurutan: {needle!r}"
        cursor = index + len(needle)


# ---------------------------------------------------------------------------
# inspect
# ---------------------------------------------------------------------------


def test_inspect_docx_rich_counts_metadata_and_no_pdf_fields(
    cli, samples: Path, validate_envelope
):
    path = samples / "rich.docx"
    result = cli("inspect", str(path), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "inspect"
    assert envelope["status"] == "ok"
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["sections"] == 2
    assert data["tables"] == 3
    assert data["images"] == 1
    assert data["headers"] == 5
    assert data["footers"] == 1
    assert data["has_headers"] is True
    assert data["has_footers"] is True
    assert data["footnotes"] == 1
    assert data["endnotes"] == 1
    assert data["comments"] == 1
    assert data["has_comments"] is True
    assert data["paragraphs"] > 0
    assert data["recommended"] == "read"
    assert "text_layer" not in data
    assert "pages_without_text" not in data

    metadata = data["metadata"]
    assert metadata["title"] == "Laporan Lengkap Sintetis"
    assert metadata["subject"] == "Uji Epic E5"
    assert metadata["creator"] == "Tim Doreader"
    assert metadata["keywords"] == "laporan, uji, docx"
    assert metadata["created"] == "2026-01-12T09:00:00Z"
    assert metadata["modified"] == "2026-01-13T10:30:00Z"
    assert metadata["last_modified_by"] == "Budi"
    assert metadata["revision"] == "3"
    assert metadata["company"] == "PT Sintetis Nusantara"
    assert metadata["application"]
    assert any("doreader read" in step for step in envelope["next"])
    assert any("doreader outline" in step for step in envelope["next"])

    markdown = cli("inspect", str(path))
    assert markdown.code == 0
    assert "Format   : DOCX (Word) (docx) - didukung" in markdown.stdout
    assert "Section  : 2" in markdown.stdout
    assert "Tabel    : 3" in markdown.stdout
    assert "Komentar : 1" in markdown.stdout
    assert "Rekomendasi: read" in markdown.stdout


def test_inspect_docx_minimal_has_empty_counts(cli, samples: Path, validate_envelope):
    result = cli("inspect", str(samples / "minimal.docx"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["sections"] == 1
    assert data["tables"] == 0
    assert data["images"] == 0
    assert data["headers"] == 0
    assert data["footers"] == 0
    assert data["has_headers"] is False
    assert data["has_footers"] is False
    assert data["footnotes"] == 0
    assert data["endnotes"] == 0
    assert data["comments"] == 0
    assert data["has_comments"] is False
    assert all("doreader outline" not in step for step in envelope["next"])


# ---------------------------------------------------------------------------
# text
# ---------------------------------------------------------------------------


def test_text_docx_rich_ordered_content_structure(cli, samples: Path, validate_envelope):
    result = cli("text", str(samples / "rich.docx"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["tracked_changes"] == "final"
    assert data["sections"] == 2
    assert data["truncated"] is False
    text = data["text"]

    _assert_in_order(
        text,
        "<!-- section: 1 -->",
        "<!-- header: default -->",
        "Header Bagian Satu",
        "<!-- /header -->",
        "Header Pertama Satu",
        "Header Genap Satu",
        "# Laporan Lengkap",
        "Paragraf dengan **tebal** dan *miring* serta ***keduanya***.",
        "[Tautan Luar](https://example.com/laporan)",
        "[Ke Bagian Dua](#bagian-dua)",
        "## Heading dari Outline",
        "- Poin bullet pertama",
        "  - Sub poin bullet",
        "1. Poin bernomor pertama",
        "  1. Sub poin bernomor",
        "2. Poin bernomor kedua",
        "Paragraf sebelum jeda halaman.",
        "<!-- page break -->",
        "Paragraf sesudah jeda halaman.",
        "Isi kotak teks",
        "Paragraf dengan catatan kaki[^1]",
        "Paragraf dengan catatan akhir[^endnote-1]",
        "Kalimat yang memerlukan komentar.",
        "Komentar (Budi, 2026-01-12): Perbaiki angka ini.",
        "Kalimat tambahan normal final.",
        "[Gambar: Logo sintetis]",
        "### Tabel 1 (bagian 1) — 4x3",
        "| Item | Nilai | Catatan |",
        "| Gabungan |  | X |",
        "| Vertikal | 10 | A |",
        "|  | 20 | B |",
        "### Tabel 2 (bagian 1) — 2x2",
        "| Sel berisi tabel | [Tabel 3] |",
        "### Tabel 3 (bagian 1) — 2x2 — bersarang di Tabel 2 sel 1,1",
        "| Sub A | Sub B |",
        "<!-- footer: default -->",
        "Halaman {{PAGE}} dari {{NUMPAGES}}",
        "<!-- /footer -->",
        "<!-- section: 2 -->",
        "<!-- header: default -->",
        "Header Bagian Dua",
        "Header Pertama Dua",
        "Header Genap Satu",
        "# Bab Dua",
        "Paragraf bagian kedua.",
        "Halaman {{PAGE}} dari {{NUMPAGES}}",
        "Footnote [^1]: Catatan kaki pertama.",
        "Endnote [^endnote-1]: Catatan akhir pertama.",
    )
    assert "dihapus" not in text
    assert "{+" not in text
    assert "{-" not in text

    # First section headers must not leak into section 2's explicit header slots.
    section_one = text.split("<!-- section: 2 -->")[0]
    section_two = text.split("<!-- section: 2 -->")[1]
    assert "Header Bagian Satu" in section_one
    assert "Header Bagian Dua" not in section_one
    assert "Header Bagian Dua" in section_two
    assert "Header Bagian Satu" not in section_two
    assert "Header Pertama Dua" in section_two
    assert "Header Pertama Satu" not in section_two
    assert "Footer" not in section_one  # footer displayed as <-- footer: default -->

    headers_footers = data["headers_footers"]
    assert len(headers_footers) == 2
    first, second = headers_footers
    assert first["title_page"] is True
    assert first["headers"]["default"] == {
        "present": True,
        "linked_to_previous": False,
        "part": "word/header1.xml",
        "fields": [],
        "text": "Header Bagian Satu",
    }
    assert first["headers"]["first"]["text"] == "Header Pertama Satu"
    assert first["headers"]["even"]["text"] == "Header Genap Satu"
    assert first["footers"]["default"]["text"] == "Halaman {{PAGE}} dari {{NUMPAGES}}"
    assert first["footers"]["default"]["fields"] == ["PAGE", "NUMPAGES"]
    assert first["footers"]["default"]["linked_to_previous"] is False

    assert second["headers"]["default"]["text"] == "Header Bagian Dua"
    assert second["headers"]["default"]["linked_to_previous"] is False
    assert second["headers"]["first"]["text"] == "Header Pertama Dua"
    assert second["headers"]["first"]["linked_to_previous"] is False
    assert second["headers"]["even"]["text"] == "Header Genap Satu"
    assert second["headers"]["even"]["linked_to_previous"] is True
    assert second["headers"]["even"]["part"] == first["headers"]["even"]["part"]
    assert second["footers"]["default"]["linked_to_previous"] is True
    assert second["footers"]["default"]["text"] == "Halaman {{PAGE}} dari {{NUMPAGES}}"
    assert second["footers"]["default"]["fields"] == ["PAGE", "NUMPAGES"]
    assert second["footers"]["default"]["part"] == first["footers"]["default"]["part"]

    assert data["comments"] == [
        {
            "id": "0",
            "author": "Budi",
            "date": "2026-01-12T09:00:00Z",
            "date_display": "2026-01-12",
            "initials": "B",
            "text": "Perbaiki angka ini.",
            "anchor": {"section": 1, "paragraph": 16},
        }
    ]
    assert data["footnotes"] == [
        {"number": 1, "id": "1", "text": "Catatan kaki pertama."}
    ]
    assert data["endnotes"] == [
        {"number": 1, "id": "1", "text": "Catatan akhir pertama."}
    ]
    tables = data["tables"]
    assert [entry["index"] for entry in tables] == [1, 2, 3]
    assert tables[0]["rows"] == 4
    assert tables[0]["cols"] == 3
    assert tables[0]["header_row"] is True
    assert tables[0]["merged"] is True
    assert tables[2]["section"] == 1


def test_text_docx_tracked_changes_all_shows_insertions_and_deletions(
    cli, samples: Path, validate_envelope
):
    result = cli(
        "text",
        str(samples / "rich.docx"),
        "--tracked-changes",
        "all",
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["data"]["tracked_changes"] == "all"
    text = envelope["data"]["text"]
    assert "Kalimat {+tambahan+} normal {-dihapus-} final." in text

    markdown = cli("text", str(samples / "rich.docx"), "--tracked-changes", "all")
    assert markdown.code == 0
    assert "Kalimat {+tambahan+} normal {-dihapus-} final." in markdown.stdout


def test_text_docx_minimal_succeeds_without_tables_images_headers(
    cli, samples: Path, validate_envelope
):
    result = cli("text", str(samples / "minimal.docx"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["sections"] == 1
    assert data["tables"] == []
    assert data["comments"] == []
    assert data["footnotes"] == []
    assert data["endnotes"] == []
    assert data["text"] == (
        "<!-- section: 1 -->\n\n"
        "Dokumen minimal hanya berisi paragraf.\n\n"
        "Paragraf kedua tanpa tabel, gambar, atau header.\n"
    )
    footers = data["headers_footers"][0]
    for group in ("headers", "footers"):
        for kind in ("default", "first", "even"):
            entry = footers[group][kind]
            assert entry["present"] is False
            assert entry["text"] is None
            assert entry["fields"] == []
    assert "Tabel" not in data["text"]
    assert "Gambar" not in data["text"]
    assert "<!-- header:" not in data["text"]
    assert "<!-- footer:" not in data["text"]


def test_text_docx_max_chars_truncates_and_suggests_continuation(
    cli, samples: Path, validate_envelope
):
    result = cli(
        "text",
        str(samples / "rich.docx"),
        "--max-chars",
        "120",
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["truncated"] is True
    assert data["chars_returned"] == 120
    assert data["chars_total"] > 120
    assert len(data["text"]) > 120
    assert "[... terpotong: menampilkan 120 dari" in data["text"]
    assert any("terpotong" in warning for warning in envelope["warnings"])
    assert any("doreader text" in step for step in envelope["next"])


def test_text_docx_page_filter_is_usage_error(cli, samples: Path, validate_envelope):
    result = cli(
        "text",
        str(samples / "rich.docx"),
        "--pages",
        "1",
        "--format",
        "json",
    )
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 2
    assert "section" in envelope["error"]["hint"]
    assert envelope["error"]["next"]


# ---------------------------------------------------------------------------
# metadata & outline
# ---------------------------------------------------------------------------


def test_metadata_docx_core_app_and_custom_properties(
    cli, samples: Path, validate_envelope
):
    result = cli("metadata", str(samples / "rich.docx"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["title"] == "Laporan Lengkap Sintetis"
    assert data["subject"] == "Uji Epic E5"
    assert data["creator"] == "Tim Doreader"
    assert data["keywords"] == "laporan, uji, docx"
    assert data["created"] == "2026-01-12T09:00:00Z"
    assert data["modified"] == "2026-01-13T10:30:00Z"
    assert data["last_modified_by"] == "Budi"
    assert data["revision"] == "3"
    assert data["company"] == "PT Sintetis Nusantara"
    assert data["application"]
    assert data["custom"] == {
        "Departemen": "Keuangan",
        "Tingkat": "Rahasia",
        "Revisi": 7,
    }
    assert data["core"]["title"] == "Laporan Lengkap Sintetis"
    assert data["app"]["company"] == "PT Sintetis Nusantara"

    markdown = cli("metadata", str(samples / "rich.docx"))
    assert markdown.code == 0
    assert markdown.stdout.startswith("doreader metadata\n")
    assert "Format        : DOCX" in markdown.stdout
    assert "Judul         : Laporan Lengkap Sintetis" in markdown.stdout
    assert "Perusahaan    : PT Sintetis Nusantara" in markdown.stdout
    assert "  Departemen: Keuangan" in markdown.stdout

    minimal = cli("metadata", str(samples / "minimal.docx"), "--format", "json")
    assert minimal.code == 0
    minimal_envelope = validate_envelope(minimal.json())
    assert minimal_envelope["warnings"] == []
    minimal_data = minimal_envelope["data"]
    assert minimal_data["custom"] == {}
    assert minimal_data["title"] is None


def test_outline_docx_heading_styles_and_outline_lvl(
    cli, samples: Path, validate_envelope
):
    result = cli("outline", str(samples / "rich.docx"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["sections"] == 2
    assert data["has_outline"] is True
    assert data["count"] == 3
    assert data["outline"] == [
        {"level": 1, "title": "Laporan Lengkap"},
        {"level": 2, "title": "Heading dari Outline"},
        {"level": 1, "title": "Bab Dua"},
    ]

    markdown = cli("outline", str(samples / "rich.docx"))
    assert markdown.code == 0
    assert markdown.stdout.splitlines()[0] == "doreader outline - 3 heading"
    assert "- Laporan Lengkap" in markdown.stdout.splitlines()
    assert "  - Heading dari Outline" in markdown.stdout.splitlines()
    assert "- Bab Dua" in markdown.stdout.splitlines()

    minimal = cli("outline", str(samples / "minimal.docx"), "--format", "json")
    assert minimal.code == 0
    minimal_envelope = validate_envelope(minimal.json())
    assert minimal_envelope["data"]["has_outline"] is False
    assert minimal_envelope["data"]["count"] == 0
    assert minimal_envelope["data"]["outline"] == []
    assert any("doreader text" in step for step in minimal_envelope["next"])
    minimal_md = cli("outline", str(samples / "minimal.docx"))
    assert minimal_md.code == 0
    assert "tidak memiliki heading" in minimal_md.stdout


# ---------------------------------------------------------------------------
# tables
# ---------------------------------------------------------------------------


def test_tables_docx_merged_header_nested_and_golden_csv(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "docx-tables"
    result = cli(
        "tables",
        str(samples / "rich.docx"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "tables"
    assert envelope["status"] == "ok"
    assert envelope["source"]["format"] == "docx"
    warnings = " ".join(envelope["warnings"])
    assert "sel gabungan" in warnings
    assert "bersarang" in warnings

    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["sections"] == 2
    assert data["count"] == 3
    assert data["out_dir"] == str((out / "tables").resolve())
    assert data["tables_json"] == str((out / "tables" / "tables.json").resolve())
    assert len(data["tables"]) == 3

    for index, (entry, golden) in enumerate(zip(data["tables"], GOLDEN_TABLES, strict=True), 1):
        assert entry["index"] == index
        assert entry["section"] == 1
        assert isinstance(entry["paragraph"], int)
        assert entry["file"] == f"table-{index:03d}.csv"
        csv_path = Path(entry["path"])
        assert csv_path.is_absolute()
        assert csv_path == (out / "tables" / entry["file"]).resolve()
        assert csv_path.read_text(encoding="utf-8") == golden

    table1 = data["tables"][0]
    assert table1["rows"] == 4
    assert table1["cols"] == 3
    assert table1["header_row"] is True
    assert table1["header_rows"] == [0]
    assert table1["merged"] is True
    assert table1["merged_cells"] == MERGED_CELLS_1
    assert table1["anchor"] == {
        "section": 1,
        "paragraph": table1["paragraph"],
        "cell_path": [],
    }
    assert table1["nested"] is False
    assert table1["parent"] is None

    table2 = data["tables"][1]
    assert table2["rows"] == 2
    assert table2["cols"] == 2
    assert table2["merged"] is False
    assert table2["nested"] is False

    table3 = data["tables"][2]
    assert table3["rows"] == 2
    assert table3["cols"] == 2
    assert table3["nested"] is True
    assert table3["parent"] == 2
    assert table3["cell"] == [1, 1]
    assert table3["anchor"]["cell_path"] == [{"table": 2, "row": 1, "col": 1}]

    tables_json = json.loads(
        (out / "tables" / "tables.json").read_text(encoding="utf-8")
    )
    assert tables_json["schema_version"] == "1.0"
    assert tables_json["format"] == "docx"
    assert tables_json["sections"] == 2
    assert tables_json["count"] == 3
    assert tables_json["tables"] == data["tables"]
    assert "Sel gabungan" in tables_json["notes"]
    assert "bersarang" in tables_json["notes"]
    for json_entry in tables_json["tables"]:
        assert Path(json_entry["path"]).is_file()

    markdown = cli("tables", str(samples / "rich.docx"), "--out", str(out))
    assert markdown.code == 0
    assert "Tabel 1 (bagian 1) — 4x3" in markdown.stdout
    assert "Sel gabungan: (1,0) 1x2, (2,0) 2x1" in markdown.stdout
    assert "bersarang di Tabel 2 sel 1,1" in markdown.stdout

    csv_output = cli(
        "tables", str(samples / "rich.docx"), "--out", str(out), "--format", "csv"
    )
    assert csv_output.code == 0
    assert GOLDEN_TABLE_1 in csv_output.stdout
    assert GOLDEN_TABLE_2 in csv_output.stdout
    assert GOLDEN_TABLE_3 in csv_output.stdout


def test_tables_docx_minimal_is_empty_and_cleans_stale_artifacts(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "docx-tables-min"
    rich = cli(
        "tables",
        str(samples / "rich.docx"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert rich.code == 0
    assert len(list((out / "tables").glob("table-*.csv"))) == 3

    result = cli(
        "tables",
        str(samples / "minimal.docx"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["sections"] == 1
    assert data["count"] == 0
    assert data["tables"] == []
    assert list((out / "tables").glob("table-*.csv")) == []
    tables_json = json.loads(Path(data["tables_json"]).read_text(encoding="utf-8"))
    assert tables_json["count"] == 0
    assert tables_json["tables"] == []

    markdown = cli(
        "tables", str(samples / "minimal.docx"), "--out", str(out), "--format", "md"
    )
    assert markdown.code == 0
    assert "Tidak ada tabel pada dokumen DOCX ini." in markdown.stdout

    pages_error = cli(
        "tables",
        str(samples / "rich.docx"),
        "--pages",
        "1",
        "--format",
        "json",
    )
    assert pages_error.code == 2
    error_envelope = validate_envelope(pages_error.json())
    assert error_envelope["error"]["code"] == 2
    hint = error_envelope["error"]["hint"]
    assert "section" in hint or "--pages" in hint


# ---------------------------------------------------------------------------
# read integration
# ---------------------------------------------------------------------------


def test_read_docx_rich_builds_bundle_with_markers_and_manifest(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "bundle"
    result = cli(
        "read",
        str(samples / "rich.docx"),
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "read"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    warnings = " ".join(envelope["warnings"])
    assert "gabungan" in warnings
    assert "bersarang" in warnings
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["bundle_dir"] == str(bundle.resolve())
    assert data["out_dir"] == str(bundle.resolve())
    assert data["sections"] == 2
    assert data["tracked_changes"] == "final"
    assert data["tables_requested"] is True
    assert data["images_requested"] is False
    assert data["truncated"] is False
    assert data["counts"] == {
        "sections": 2,
        "tables": 3,
        "images": 0,
        "footnotes": 1,
        "endnotes": 1,
        "comments": 1,
        "headers": 5,
        "footers": 1,
    }

    outputs = data["outputs"]
    content_path = Path(outputs["content"])
    meta_path = Path(outputs["meta"])
    manifest_path = Path(outputs["manifest"])
    tables_json_path = Path(outputs["tables_json"])
    assert content_path == (bundle / "content.md").resolve()
    assert meta_path == (bundle / "meta.json").resolve()
    assert manifest_path == (bundle / "manifest.json").resolve()
    assert tables_json_path == (bundle / "tables" / "tables.json").resolve()
    for path in (content_path, meta_path, manifest_path, tables_json_path):
        assert path.is_file()
    assert outputs["images_json"] is None
    assert outputs["images"] == []
    assert outputs["ocr"] is None
    assert len(outputs["tables"]) == 3
    for index, (csv_value, golden) in enumerate(
        zip(outputs["tables"], GOLDEN_TABLES, strict=True), 1
    ):
        csv_path = Path(csv_value)
        assert csv_path.is_absolute()
        assert csv_path == (bundle / "tables" / f"table-{index:03d}.csv").resolve()
        assert csv_path.read_text(encoding="utf-8") == golden

    content = content_path.read_text(encoding="utf-8")
    assert data["chars_total"] == len(content)
    assert data["text"] == content
    for index in (1, 2, 3):
        assert f"[Tabel {index} → tables/table-{index:03d}.csv]" in content
    _assert_in_order(
        content,
        "<!-- section: 1 -->",
        "<!-- header: default -->",
        "Header Bagian Satu",
        "# Laporan Lengkap",
        "Paragraf dengan **tebal**",
        "[Tautan Luar](https://example.com/laporan)",
        "<!-- page break -->",
        "Isi kotak teks",
        "Paragraf dengan catatan kaki[^1]",
        "Komentar (Budi, 2026-01-12): Perbaiki angka ini.",
        "Kalimat tambahan normal final.",
        "[Gambar: Logo sintetis]",
        "[Tabel 1 → tables/table-001.csv]",
        "[Tabel 2 → tables/table-002.csv]",
        "[Tabel 3 → tables/table-003.csv]",
        "<!-- footer: default -->",
        "Halaman {{PAGE}} dari {{NUMPAGES}}",
        "<!-- /footer -->",
        "<!-- section: 2 -->",
        "Header Bagian Dua",
        "# Bab Dua",
        "Paragraf bagian kedua.",
        "Footnote [^1]: Catatan kaki pertama.",
        "Endnote [^endnote-1]: Catatan akhir pertama.",
    )
    assert "dihapus" not in content

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.0"
    assert manifest["command"] == "read"
    assert manifest["status"] == "ok"
    assert manifest["output_dir"] == str(bundle.resolve())
    assert manifest["outputs"]["tables"] == outputs["tables"]
    assert manifest["counts"] == data["counts"]
    assert manifest["warnings"] == envelope["warnings"]
    assert manifest["tracked_changes"] == "final"
    assert manifest["headers_footers"] == data["headers_footers"]
    assert manifest["comments"] == data["comments"]
    assert manifest["footnotes"] == data["footnotes"]
    assert manifest["endnotes"] == data["endnotes"]
    manifest_hf = manifest["headers_footers"]
    assert manifest_hf[0]["headers"]["default"]["text"] == "Header Bagian Satu"
    assert manifest_hf[1]["headers"]["default"]["text"] == "Header Bagian Dua"
    assert manifest_hf[1]["footers"]["default"]["linked_to_previous"] is True
    assert manifest_hf[1]["footers"]["default"]["text"] == "Halaman {{PAGE}} dari {{NUMPAGES}}"

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["format"] == "docx"
    assert meta["title"] == "Laporan Lengkap Sintetis"
    assert meta["custom"]["Departemen"] == "Keuangan"


def test_read_docx_tracked_changes_all_and_images_extract(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "tracked-all"
    result = cli(
        "read",
        str(samples / "rich.docx"),
        "--tracked-changes",
        "all",
        "--images",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["tracked_changes"] == "all"
    assert data["images_requested"] is True
    assert data["counts"]["images"] == 1
    assert len(data["outputs"]["images"]) == 1
    assert Path(data["outputs"]["images"][0]).is_file()
    assert Path(data["outputs"]["images_json"]).is_file()
    assert data["images"][0]["file"] == "image-001.png"
    assert data["images"][0]["alt"] == "Logo sintetis"
    assert not any("E6" in warning or "--images" in warning for warning in envelope["warnings"])
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "Kalimat {+tambahan+} normal {-dihapus-} final." in content
    assert "![Logo sintetis](images/image-001.png)" in content


def test_read_docx_minimal_and_no_tables_and_truncation(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "minimal"
    result = cli(
        "read",
        str(samples / "minimal.docx"),
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["counts"] == {
        "sections": 1,
        "tables": 0,
        "images": 0,
        "footnotes": 0,
        "endnotes": 0,
        "comments": 0,
        "headers": 0,
        "footers": 0,
    }
    assert data["tables"] == []
    assert data["outputs"]["tables"] == []
    tables_json = json.loads(
        Path(data["outputs"]["tables_json"]).read_text(encoding="utf-8")
    )
    assert tables_json["count"] == 0
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "Dokumen minimal hanya berisi paragraf." in content
    assert "[Tabel" not in content

    no_tables_bundle = tmp_path / "no-tables"
    no_tables = cli(
        "read",
        str(samples / "rich.docx"),
        "--no-tables",
        "--out",
        str(no_tables_bundle),
        "--format",
        "json",
    )
    assert no_tables.code == 0, no_tables.stderr
    no_tables_data = validate_envelope(no_tables.json())["data"]
    assert no_tables_data["tables_requested"] is False
    assert no_tables_data["counts"]["tables"] == 0
    assert no_tables_data["outputs"]["tables"] == []
    assert no_tables_data["outputs"]["tables_json"] is None
    assert not (no_tables_bundle / "tables").exists()
    inline_content = (no_tables_bundle / "content.md").read_text(encoding="utf-8")
    assert "[Tabel 1 →" not in inline_content
    assert "| Item | Nilai | Catatan |" in inline_content
    assert "| Sub A | Sub B |" in inline_content

    truncated_bundle = tmp_path / "truncated"
    truncated = cli(
        "read",
        str(samples / "rich.docx"),
        "--max-chars",
        "120",
        "--out",
        str(truncated_bundle),
        "--format",
        "json",
    )
    assert truncated.code == 0, truncated.stderr
    truncated_envelope = validate_envelope(truncated.json())
    truncated_data = truncated_envelope["data"]
    assert truncated_data["truncated"] is True
    assert truncated_data["chars_returned"] == 120
    full_content = (truncated_bundle / "content.md").read_text(encoding="utf-8")
    assert len(full_content) == truncated_data["chars_total"]
    assert truncated_data["chars_total"] > 120
    assert "[... terpotong: menampilkan 120 dari" in truncated_data["text"]
    assert "[Tabel 3 → tables/table-003.csv]" in full_content
    assert any("terpotong" in warning for warning in truncated_envelope["warnings"])
    assert any("doreader text" in step for step in truncated_envelope["next"])

    pages_error = cli(
        "read",
        str(samples / "rich.docx"),
        "--pages",
        "1",
        "--out",
        str(tmp_path / "pages-error"),
        "--format",
        "json",
    )
    assert pages_error.code == 2
    pages_envelope = validate_envelope(pages_error.json())
    assert pages_envelope["error"]["code"] == 2
    assert "section" in pages_envelope["error"]["hint"]


def test_read_docx_markdown_output_and_determinism(
    cli, samples: Path, tmp_path: Path
):
    bundle = tmp_path / "det"
    first = cli("read", str(samples / "rich.docx"), "--out", str(bundle), "--format", "json")
    assert first.code == 0, first.stderr
    snapshot = _bundle_files(bundle)
    second = cli("read", str(samples / "rich.docx"), "--out", str(bundle), "--format", "json")
    assert second.code == 0, second.stderr
    assert first.stdout == second.stdout
    assert _bundle_files(bundle) == snapshot

    text_first = cli("text", str(samples / "rich.docx"), "--format", "json")
    text_second = cli("text", str(samples / "rich.docx"), "--format", "json")
    assert text_first.code == text_second.code == 0
    assert text_first.stdout == text_second.stdout

    tables_first = cli(
        "tables", str(samples / "rich.docx"), "--out", str(tmp_path / "dt"), "--format", "json"
    )
    tables_second = cli(
        "tables", str(samples / "rich.docx"), "--out", str(tmp_path / "dt"), "--format", "json"
    )
    assert tables_first.code == tables_second.code == 0
    assert tables_first.stdout == tables_second.stdout

    markdown_bundle = tmp_path / "md"
    markdown = cli("read", str(samples / "rich.docx"), "--out", str(markdown_bundle))
    assert markdown.code == 0, markdown.stderr
    assert "doreader read" in markdown.stdout
    assert "content.md" in markdown.stdout
    assert "[Tabel 1 → tables/table-001.csv]" in markdown.stdout
    assert "Header Bagian Satu" in markdown.stdout
    assert str(markdown_bundle.resolve()) in markdown.stdout


def test_read_docx_does_not_write_outside_out(cli, samples: Path, tmp_path: Path):
    from conftest import run_cli

    workdir = tmp_path / "cwd"
    workdir.mkdir()
    out = tmp_path / "only-out"
    result = run_cli(
        "read",
        str(samples / "rich.docx"),
        "--out",
        str(out),
        "--format",
        "json",
        cwd=workdir,
    )
    assert result.code == 0, result.stderr
    assert list(workdir.iterdir()) == []
    relative = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert relative == [
        "content.md",
        "manifest.json",
        "meta.json",
        "tables/table-001.csv",
        "tables/table-002.csv",
        "tables/table-003.csv",
        "tables/tables.json",
    ]


# ---------------------------------------------------------------------------
# errors & capability gating
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command_name", ["inspect", "text", "tables", "metadata", "outline"])
@pytest.mark.parametrize(
    ("filename", "expected_format", "hint_fragment"),
    [
        ("legacy.doc", "doc", "simpan ulang sebagai .docx"),
        ("encrypted.docx", "office-encrypted", "enkripsi"),
        ("corrupt.docx", "corrupt-zip", "rusak"),
        ("ooxml-unknown.docx", "ooxml", "hanya mendukung pdf dan docx"),
    ],
)
def test_docx_structured_exit_3_for_legacy_encrypted_corrupt_non_docx(
    cli,
    samples: Path,
    tmp_path: Path,
    validate_envelope,
    command_name,
    filename,
    expected_format,
    hint_fragment,
):
    args = [command_name, str(samples / filename), "--format", "json"]
    if command_name == "tables":
        args.extend(["--out", str(tmp_path / "err-out")])
    result = cli(*args)
    assert result.code == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["command"] == command_name
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert envelope["error"]["hint"]
    assert hint_fragment in envelope["error"]["hint"].lower()
    assert envelope["error"]["details"]["format"] == expected_format
    assert envelope["error"]["next"]


@pytest.mark.parametrize("filename", ["legacy.doc", "encrypted.docx", "corrupt.docx"])
def test_read_docx_structured_exit_3(
    cli, samples: Path, tmp_path: Path, validate_envelope, filename
):
    result = cli(
        "read",
        str(samples / filename),
        "--out",
        str(tmp_path / "err-read"),
        "--format",
        "json",
    )
    assert result.code == 3
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "read"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert envelope["error"]["hint"]
    assert envelope["error"]["next"]


def test_docx_pdf_only_commands_still_exit_5(cli, samples: Path, validate_envelope):
    for command_name in ("pages", "ocr"):
        result = cli(
            command_name,
            str(samples / "sample.docx"),
            "--out",
            str(samples / "should-not-exist"),
            "--format",
            "json",
        )
        assert result.code == 5, command_name
        envelope = validate_envelope(result.json())
        assert envelope["command"] == command_name
        assert envelope["status"] == "error"
        assert envelope["data"] is None
        assert envelope["error"]["code"] == 5
        assert "belum diimplementasikan" in envelope["error"]["message"]
        assert envelope["error"]["hint"]
        assert envelope["error"]["next"]


def test_docx_read_extension_mismatch_warns_but_succeeds(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "fake-ext"
    result = cli(
        "read",
        str(samples / "fake.pdf"),
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    # fake.pdf contains DOCX bytes; format is detected from content.
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["format"] == "docx"
    assert any("tidak sesuai" in warning for warning in envelope["warnings"])
    assert (bundle / "content.md").is_file()
