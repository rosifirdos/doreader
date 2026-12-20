"""Integration tests: ``doreader read`` PDF pipeline bundle (FR-20, FR-22, FR-24, FR-18)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import run_cli

PASSWORD = "sandi-salah-sekali-999"

GOLDEN_TABLE_1 = "Item,Nilai\nAnggaran,100\nRealisasi,90\n"
GOLDEN_TABLE_2 = (
    "Kode,Nama,Status\nA-01,Pembelian,Selesai\nA-02,Penjualan,Proses\nA-03,Gudang,Selesai\n"
)
GOLDEN_TABLE_3 = "Kuartal,Pendapatan,Beban\nQ1,1000,800\nQ2,1200,900\n"


def _bundle_files(bundle: Path) -> dict[str, bytes]:
    return {
        path.relative_to(bundle).as_posix(): path.read_bytes()
        for path in sorted(bundle.rglob("*"))
        if path.is_file()
    }


def test_read_builds_bundle_with_content_manifest_tables(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "bundle"
    result = cli(
        "read",
        str(samples / "tables.pdf"),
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
    assert envelope["warnings"] == []
    assert envelope["source"]["path"] == str((samples / "tables.pdf").resolve())

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["bundle_dir"] == str(bundle.resolve())
    assert data["out_dir"] == str(bundle.resolve())
    assert data["pages_total"] == 3
    assert data["pages"] == [1, 2, 3]
    assert data["tables_requested"] is True
    assert data["truncated"] is False
    assert data["counts"] == {"pages": 3, "tables": 3, "images": 0}
    assert "<!-- page: 1 -->" in data["text"]
    assert "<!-- /page -->" in data["text"]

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
    assert len(outputs["tables"]) == 3
    for index, csv_value in enumerate(outputs["tables"], 1):
        csv_path = Path(csv_value)
        assert csv_path.is_absolute()
        assert csv_path.is_file()
        assert csv_path == (bundle / "tables" / f"table-{index:03d}.csv").resolve()
    assert Path(outputs["tables"][0]).read_text(encoding="utf-8") == GOLDEN_TABLE_1
    assert Path(outputs["tables"][1]).read_text(encoding="utf-8") == GOLDEN_TABLE_2
    assert Path(outputs["tables"][2]).read_text(encoding="utf-8") == GOLDEN_TABLE_3

    content = content_path.read_text(encoding="utf-8")
    for index in (1, 2, 3):
        assert f"[Tabel {index} → tables/table-{index:03d}.csv]" in content
    assert "Laporan tabel sintetis halaman 1." in content
    assert "<!-- page: 3 -->" in content
    # The printed text matches content.md (not truncated).
    assert data["text"].strip() == content.strip()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.0"
    assert manifest["command"] == "read"
    assert manifest["status"] == "ok"
    assert manifest["source"]["path"] == str((samples / "tables.pdf").resolve())
    assert manifest["output_dir"] == str(bundle.resolve())
    assert manifest["outputs"]["tables"] == outputs["tables"]
    assert manifest["outputs"]["content"] == str(content_path)
    assert manifest["counts"] == {"pages": 3, "tables": 3, "images": 0}
    assert manifest["warnings"] == []
    # Every CSV path is listed both in manifest and content.md.
    for csv_value in manifest["outputs"]["tables"]:
        assert Path(csv_value).name in content

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["format"] == "pdf"
    assert meta["pages"] == 3


def test_read_no_tables_flag_skips_table_extraction(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "no-tables"
    result = cli(
        "read",
        str(samples / "tables.pdf"),
        "--no-tables",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["tables_requested"] is False
    assert data["counts"]["tables"] == 0
    assert data["outputs"]["tables"] == []
    assert data["outputs"]["tables_json"] is None
    assert not (bundle / "tables").exists()
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "[Tabel" not in content
    assert any("<!-- page: 1 -->" in content for _ in [0])


def test_read_no_tables_found_warns_pages_suggestion(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "no-tables-found"
    result = cli(
        "read",
        str(samples / "sample.pdf"),
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["counts"]["tables"] == 0
    assert data["outputs"]["tables"] == []
    warnings = " ".join(envelope["warnings"]).lower()
    assert "tidak ada tabel" in warnings
    assert "pages" in warnings
    assert any("doreader pages" in step for step in envelope["next"])
    tables_json = json.loads(Path(data["outputs"]["tables_json"]).read_text(encoding="utf-8"))
    assert tables_json["count"] == 0
    manifest = json.loads(Path(data["outputs"]["manifest"]).read_text(encoding="utf-8"))
    assert any("tidak ada tabel" in warning.lower() for warning in manifest["warnings"])


def test_read_with_images_embeds_references(cli, samples: Path, tmp_path: Path, validate_envelope):
    bundle = tmp_path / "with-images"
    result = cli(
        "read",
        str(samples / "images.pdf"),
        "--images",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["images_requested"] is True
    assert data["counts"] == {"pages": 2, "tables": 0, "images": 2}
    assert len(data["outputs"]["images"]) == 2
    for image_value in data["outputs"]["images"]:
        assert Path(image_value).is_file()
        assert Path(image_value).is_absolute()
    assert Path(data["outputs"]["images_json"]).is_file()

    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "![Gambar 1: hal. 1](images/image-001.png)" in content
    assert "![Gambar 2: hal. 1](images/image-002.jpeg)" in content
    manifest = json.loads(Path(data["outputs"]["manifest"]).read_text(encoding="utf-8"))
    assert manifest["outputs"]["images"] == data["outputs"]["images"]
    assert manifest["counts"]["images"] == 2


def test_read_pages_filter_and_merged_table(cli, samples: Path, tmp_path: Path, validate_envelope):
    bundle = tmp_path / "page-2"
    result = cli(
        "read",
        str(samples / "tables.pdf"),
        "--pages",
        "2",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    data = validate_envelope(result.json())["data"]
    assert data["pages"] == [2]
    assert data["counts"]["tables"] == 1
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "<!-- page: 1 -->" not in content
    assert "<!-- page: 2 -->" in content
    assert "[Tabel 1 → tables/table-001.csv]" in content
    assert Path(data["outputs"]["tables"][0]).read_text(encoding="utf-8") == GOLDEN_TABLE_2

    merged = tmp_path / "merged"
    result = cli(
        "read",
        str(samples / "merged-table.pdf"),
        "--out",
        str(merged),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert any("sel gabungan" in warning for warning in envelope["warnings"])
    tables_json = json.loads(
        Path(envelope["data"]["outputs"]["tables_json"]).read_text(encoding="utf-8")
    )
    assert tables_json["tables"][0]["merged"] is True
    assert len(tables_json["tables"][0]["merged_cells"]) == 2


def test_read_max_chars_truncates_printed_text_but_keeps_content_file(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "truncated"
    result = cli(
        "read",
        str(samples / "tables.pdf"),
        "--max-chars",
        "120",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["truncated"] is True
    assert data["chars_returned"] == 120
    assert data["chars_total"] > 120
    assert len(data["text"]) > 120  # includes explicit truncation marker
    assert "[... terpotong: menampilkan 120 dari" in data["text"]
    full_content = (bundle / "content.md").read_text(encoding="utf-8")
    assert len(full_content) == data["chars_total"]
    assert "[Tabel 3 → tables/table-003.csv]" in full_content
    assert any("terpotong" in warning for warning in envelope["warnings"])
    assert any("doreader text" in step for step in envelope["next"])
    manifest = json.loads(Path(data["outputs"]["manifest"]).read_text(encoding="utf-8"))
    assert manifest["counts"]["tables"] == 3


def test_read_max_chars_invalid_is_usage_error(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    result = cli(
        "read",
        str(samples / "sample.pdf"),
        "--max-chars",
        "0",
        "--out",
        str(tmp_path / "x"),
        "--format",
        "json",
    )
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 2


def test_read_ocr_modes_without_backend_never_crash(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    # mixed.pdf page 2 has no text layer and page 3 is a partial text layer + image.
    for mode in ("auto", "never", "force"):
        bundle = tmp_path / f"ocr-{mode}"
        result = cli(
            "read",
            str(samples / "mixed.pdf"),
            "--no-tables",
            "--ocr",
            mode,
            "--out",
            str(bundle),
            "--format",
            "json",
            env={"DOREADER_OCR_BACKEND": "none"},
        )
        assert result.code == 0, result.stderr
        envelope = validate_envelope(result.json())
        assert envelope["status"] == "ok"
        data = envelope["data"]
        assert data["ocr_mode"] == mode
        assert data["outputs"]["ocr"] is None
        assert not (bundle / "ocr.json").exists()
        warnings = " ".join(envelope["warnings"])
        if mode == "never":
            assert "tidak memiliki lapisan teks" in warnings
            assert "--ocr never" in warnings
            assert "pip install -r requirements-ocr.txt" not in warnings
        else:
            assert "backend OCR tidak tersedia" in warnings
            assert "pip install -r requirements-ocr.txt" in warnings
            assert "pip install -r requirements-ocr.txt" in envelope["next"]
        # Text-layer pages are still included in the bundle.
        content = (bundle / "content.md").read_text(encoding="utf-8")
        assert "Halaman pertama memiliki lapisan teks lengkap" in content


def test_read_encrypted_pdf(cli, samples: Path, tmp_path: Path, validate_envelope):
    no_pw = cli(
        "read",
        str(samples / "encrypted.pdf"),
        "--out",
        str(tmp_path / "no-pw"),
        "--format",
        "json",
    )
    assert no_pw.code == 3
    assert validate_envelope(no_pw.json())["error"]["code"] == 3

    wrong = cli(
        "read",
        str(samples / "encrypted.pdf"),
        "--password",
        "PwSalah-9f3k",
        "--out",
        str(tmp_path / "wrong"),
        "--format",
        "json",
    )
    assert wrong.code == 3
    assert "PwSalah-9f3k" not in wrong.stdout

    bundle = tmp_path / "right"
    ok = cli(
        "read",
        str(samples / "encrypted.pdf"),
        "--password",
        "rahasia",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert ok.code == 0, ok.stderr
    assert PASSWORD not in ok.stdout
    assert PASSWORD not in ok.stderr
    for path in bundle.rglob("*"):
        if path.is_file():
            assert PASSWORD not in path.read_text(encoding="utf-8", errors="ignore")


@pytest.mark.parametrize(
    ("filename", "expected_code"),
    [
        ("corrupt.pdf", 3),
        ("notes.txt", 3),
        ("sample.docx", 5),
        ("missing.pdf", 2),
    ],
)
def test_read_error_codes(
    cli, samples: Path, tmp_path: Path, validate_envelope, filename, expected_code
):
    result = cli(
        "read",
        str(samples / filename),
        "--out",
        str(tmp_path / "err"),
        "--format",
        "json",
    )
    assert result.code == expected_code
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "read"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == expected_code
    assert envelope["error"]["hint"]
    if expected_code != 2:
        assert envelope["error"]["next"]


def test_read_light_corrupt_repaired(cli, samples: Path, tmp_path: Path, validate_envelope):
    bundle = tmp_path / "repair"
    result = cli(
        "read",
        str(samples / "light-corrupt.pdf"),
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("dipulihkan" in warning for warning in envelope["warnings"])
    assert (bundle / "content.md").is_file()


def test_read_markdown_output_shows_bundle_and_references(cli, samples: Path, tmp_path: Path):
    bundle = tmp_path / "md"
    result = cli("read", str(samples / "tables.pdf"), "--out", str(bundle))
    assert result.code == 0, result.stderr
    assert "doreader read" in result.stdout
    assert "content.md" in result.stdout
    assert "[Tabel 1 → tables/table-001.csv]" in result.stdout
    assert str(bundle.resolve()) in result.stdout


def test_read_deterministic(cli, samples: Path, tmp_path: Path):
    bundle = tmp_path / "det"
    first = cli("read", str(samples / "tables.pdf"), "--out", str(bundle), "--format", "json")
    snapshot = _bundle_files(bundle)
    second = cli("read", str(samples / "tables.pdf"), "--out", str(bundle), "--format", "json")
    assert first.code == 0 and second.code == 0
    assert first.stdout == second.stdout
    assert _bundle_files(bundle) == snapshot

    images_bundle = tmp_path / "det-images"
    first = cli(
        "read",
        str(samples / "images.pdf"),
        "--images",
        "--out",
        str(images_bundle),
        "--format",
        "json",
    )
    snapshot = _bundle_files(images_bundle)
    second = cli(
        "read",
        str(samples / "images.pdf"),
        "--images",
        "--out",
        str(images_bundle),
        "--format",
        "json",
    )
    assert first.code == 0 and second.code == 0
    assert first.stdout == second.stdout
    assert _bundle_files(images_bundle) == snapshot


def test_read_does_not_write_outside_out(cli, samples: Path, tmp_path: Path):
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    out = tmp_path / "only-out"
    result = run_cli(
        "read",
        str(samples / "tables.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
        cwd=workdir,
    )
    assert result.code == 0, result.stderr
    assert list(workdir.iterdir()) == []
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "content.md",
        "manifest.json",
        "meta.json",
        "tables/table-001.csv",
        "tables/table-002.csv",
        "tables/table-003.csv",
        "tables/tables.json",
    ]
