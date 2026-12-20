"""Integration tests: ``doreader tables`` for PDF (FR-20, FR-21, FR-22)."""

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
GOLDEN_TABLES = [GOLDEN_TABLE_1, GOLDEN_TABLE_2, GOLDEN_TABLE_3]
MERGED_GRID = "A,BC,\nX,1,2\n,3,4\nP,Q,R\n"


def test_tables_extracts_three_golden_tables(cli, samples: Path, tmp_path: Path, validate_envelope):
    out = tmp_path / "out"
    result = cli("tables", str(samples / "tables.pdf"), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "tables"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    assert envelope["source"]["path"] == str((samples / "tables.pdf").resolve())
    assert envelope["source"]["format"] == "pdf"

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["pages_total"] == 3
    assert data["pages"] == [1, 2, 3]
    assert data["count"] == 3
    assert data["out_dir"] == str((out / "tables").resolve())
    assert data["tables_json"] == str((out / "tables" / "tables.json").resolve())
    assert len(data["tables"]) == 3

    # Accuracy against golden CSV: every cell must match (>= 98% required).
    for index, (entry, golden) in enumerate(zip(data["tables"], GOLDEN_TABLES, strict=True), 1):
        assert entry["index"] == index
        assert entry["page"] == index
        assert entry["file"] == f"table-{index:03d}.csv"
        csv_path = Path(entry["path"])
        assert csv_path.is_absolute()
        assert csv_path == (out / "tables" / entry["file"]).resolve()
        assert csv_path.read_text(encoding="utf-8") == golden
        assert entry["merged"] is False
        assert entry["merged_cells"] == []
        assert len(entry["bbox"]) == 4
        assert all(isinstance(value, (int, float)) for value in entry["bbox"])
        assert entry["bbox"][0] < entry["bbox"][2]
        assert entry["bbox"][1] < entry["bbox"][3]

    assert data["tables"][0]["rows"] == 3 and data["tables"][0]["cols"] == 2
    assert data["tables"][1]["rows"] == 4 and data["tables"][1]["cols"] == 3
    assert data["tables"][2]["rows"] == 3 and data["tables"][2]["cols"] == 3

    tables_json = json.loads((out / "tables" / "tables.json").read_text(encoding="utf-8"))
    assert tables_json["count"] == 3
    assert tables_json["pages"] == [1, 2, 3]
    assert tables_json["pages_total"] == 3
    for entry, json_entry in zip(data["tables"], tables_json["tables"], strict=True):
        assert entry == json_entry
        assert Path(json_entry["path"]).is_file()


def test_tables_pages_filter_limits_extraction(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "only-page-2"
    result = cli(
        "tables",
        str(samples / "tables.pdf"),
        "--pages",
        "2",
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["pages"] == [2]
    assert data["pages_total"] == 3
    assert data["count"] == 1
    assert data["tables"][0]["page"] == 2
    assert data["tables"][0]["index"] == 1
    assert data["tables"][0]["file"] == "table-001.csv"
    assert Path(data["tables"][0]["path"]).read_text(encoding="utf-8") == GOLDEN_TABLE_2
    tables_json = json.loads(Path(data["tables_json"]).read_text(encoding="utf-8"))
    assert tables_json["pages"] == [2]
    assert tables_json["pages_total"] == 3


def test_tables_out_of_range_pages_is_usage_error(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    result = cli(
        "tables",
        str(samples / "tables.pdf"),
        "--pages",
        "9",
        "--out",
        str(tmp_path / "o"),
        "--format",
        "json",
    )
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 2
    assert envelope["error"]["hint"]
    assert envelope["error"]["next"]


def test_tables_format_md_and_csv(cli, samples: Path, tmp_path: Path):
    md = cli("tables", str(samples / "tables.pdf"), "--out", str(tmp_path / "md"))
    assert md.code == 0, md.stderr
    assert md.stderr == ""
    assert "Tabel 1" in md.stdout
    assert "Anggaran" in md.stdout
    assert "Item" in md.stdout and "Nilai" in md.stdout
    assert "table-001.csv" in md.stdout
    assert "| ---" in md.stdout

    csv_result = cli(
        "tables",
        str(samples / "tables.pdf"),
        "--format",
        "csv",
        "--out",
        str(tmp_path / "csv"),
    )
    assert csv_result.code == 0, csv_result.stderr
    assert GOLDEN_TABLE_1.rstrip("\n") in csv_result.stdout
    assert GOLDEN_TABLE_2.rstrip("\n") in csv_result.stdout
    assert GOLDEN_TABLE_3.rstrip("\n") in csv_result.stdout


def test_tables_merged_cells_detected_and_consistent(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "merged"
    result = cli(
        "tables",
        str(samples / "merged-table.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["count"] == 1
    table = data["tables"][0]
    assert table["page"] == 1
    assert table["rows"] == 4
    assert table["cols"] == 3
    assert table["merged"] is True
    assert table["merged_cells"] == [
        {"row": 0, "col": 1, "rowspan": 1, "colspan": 2, "value": "BC"},
        {"row": 1, "col": 0, "rowspan": 2, "colspan": 1, "value": "X"},
    ]
    # Top-left cell holds the text; covered cells are empty (never shifts columns).
    assert Path(table["path"]).read_text(encoding="utf-8") == MERGED_GRID
    assert any("sel gabungan" in warning for warning in envelope["warnings"])
    assert any("merged_cells" in warning for warning in envelope["warnings"])

    tables_json = json.loads(Path(data["tables_json"]).read_text(encoding="utf-8"))
    assert tables_json["tables"][0]["merged_cells"] == table["merged_cells"]


def test_tables_merged_markdown_reports_warning(cli, samples: Path, tmp_path: Path):
    result = cli("tables", str(samples / "merged-table.pdf"), "--out", str(tmp_path / "m"))
    assert result.code == 0, result.stderr
    assert "sel gabungan" in result.stdout
    assert "Peringatan" in result.stdout


def test_tables_no_tables_returns_ok_with_pages_suggestion(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "none"
    result = cli("tables", str(samples / "sample.pdf"), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    data = envelope["data"]
    assert data["count"] == 0
    assert data["tables"] == []
    assert data["pages"] == [1, 2]
    warnings = " ".join(envelope["warnings"]).lower()
    assert "tidak ada tabel" in warnings
    assert "pages" in warnings
    assert any("doreader pages" in step for step in envelope["next"])
    tables_json = json.loads((out / "tables" / "tables.json").read_text(encoding="utf-8"))
    assert tables_json["count"] == 0
    assert tables_json["tables"] == []

    markdown = cli("tables", str(samples / "sample.pdf"), "--out", str(tmp_path / "none-md"))
    assert markdown.code == 0
    assert "Tidak ada tabel" in markdown.stdout
    assert "doreader pages" in markdown.stdout

    csv_result = cli(
        "tables",
        str(samples / "sample.pdf"),
        "--format",
        "csv",
        "--out",
        str(tmp_path / "none-csv"),
    )
    assert csv_result.code == 0
    assert csv_result.stdout == "\n"


def test_tables_encrypted_pdf_requires_password(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    missing = cli(
        "tables",
        str(samples / "encrypted.pdf"),
        "--out",
        str(tmp_path / "no-pw"),
        "--format",
        "json",
    )
    assert missing.code == 3
    envelope = validate_envelope(missing.json())
    assert envelope["error"]["code"] == 3
    assert any("--password" in step for step in envelope["error"]["next"])

    wrong = cli(
        "tables",
        str(samples / "encrypted.pdf"),
        "--password",
        "PwSalah-9f3k",
        "--out",
        str(tmp_path / "wrong-pw"),
        "--format",
        "json",
    )
    assert wrong.code == 3
    assert "PwSalah-9f3k" not in wrong.stdout

    ok = cli(
        "tables",
        str(samples / "encrypted.pdf"),
        "--password",
        "rahasia",
        "--out",
        str(tmp_path / "right-pw"),
        "--format",
        "json",
    )
    assert ok.code == 0, ok.stderr
    assert PASSWORD not in ok.stdout
    assert PASSWORD not in ok.stderr
    for path in (tmp_path / "right-pw").rglob("*"):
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
def test_tables_error_codes(
    cli, samples: Path, tmp_path: Path, validate_envelope, filename, expected_code
):
    result = cli(
        "tables",
        str(samples / filename),
        "--out",
        str(tmp_path / "err"),
        "--format",
        "json",
    )
    assert result.code == expected_code
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "tables"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == expected_code
    assert envelope["error"]["hint"]
    if expected_code != 2:
        assert envelope["error"]["next"]


def test_tables_light_corrupt_is_repaired_with_warning(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    result = cli(
        "tables",
        str(samples / "light-corrupt.pdf"),
        "--out",
        str(tmp_path / "repair"),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("dipulihkan" in warning for warning in envelope["warnings"])


def test_tables_deterministic(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "det"
    first = cli("tables", str(samples / "tables.pdf"), "--out", str(out), "--format", "json")
    snapshot = {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file()
    }
    second = cli("tables", str(samples / "tables.pdf"), "--out", str(out), "--format", "json")
    assert first.code == 0 and second.code == 0
    assert first.stdout == second.stdout
    assert {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file()
    } == snapshot


def test_tables_rerun_removes_stale_csv(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "rerun"
    assert cli("tables", str(samples / "tables.pdf"), "--out", str(out)).code == 0
    assert (out / "tables" / "table-003.csv").is_file()
    result = cli(
        "tables", str(samples / "tables.pdf"), "--pages", "1", "--out", str(out), "--format", "json"
    )
    assert result.code == 0
    data = result.json()["data"]
    assert data["count"] == 1
    assert not (out / "tables" / "table-002.csv").exists()
    assert not (out / "tables" / "table-003.csv").exists()


def test_tables_does_not_write_outside_out(cli, samples: Path, tmp_path: Path):
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    out = tmp_path / "only-out"
    result = run_cli(
        "tables",
        str(samples / "tables.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
        cwd=workdir,
    )
    assert result.code == 0, result.stderr
    assert list(workdir.iterdir()) == []
    assert sorted(p.name for p in out.rglob("*") if p.is_file()) == [
        "table-001.csv",
        "table-002.csv",
        "table-003.csv",
        "tables.json",
    ]
