"""Integration tests: ``doreader pages`` PNG rendering (FR-23)."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import run_cli

PASSWORD = "sandi-salah-sekali-999"


def _assert_valid_png(path: Path, *, width: int | None = None, height: int | None = None):
    from PIL import Image

    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(path) as image:
        assert image.format == "PNG"
        image.load()
        if width is not None:
            assert image.width == width
        if height is not None:
            assert image.height == height
        return image.size


def test_pages_renders_requested_page_at_150_dpi(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "render"
    result = cli(
        "pages",
        str(samples / "tables.pdf"),
        "--pages",
        "3",
        "--dpi",
        "150",
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "pages"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    assert envelope["warnings"] == []
    assert envelope["source"]["path"] == str((samples / "tables.pdf").resolve())

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["pages_total"] == 3
    assert data["pages"] == [3]
    assert data["dpi"] == 150
    assert data["count"] == 1
    assert data["out_dir"] == str(out.resolve())
    entry = data["files"][0]
    assert entry["page"] == 3
    png_path = Path(entry["path"])
    assert png_path.is_absolute()
    assert png_path == (out / "page-003.png").resolve()
    assert png_path.is_file()
    assert entry["size_bytes"] == png_path.stat().st_size
    size = _assert_valid_png(png_path, width=entry["width_px"], height=entry["height_px"])
    # A4 (595x842 pt) at 150 DPI ≈ 1240x1754 px.
    assert abs(size[0] - 1240) <= 2
    assert abs(size[1] - 1754) <= 2


def test_pages_default_dpi_is_150_and_multiple_pages(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "multi"
    result = cli(
        "pages",
        str(samples / "sample.pdf"),
        "--pages",
        "2,1",
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["dpi"] == 150
    assert data["pages"] == [2, 1]
    assert data["count"] == 2
    assert [entry["page"] for entry in data["files"]] == [2, 1]
    assert [Path(entry["path"]).name for entry in data["files"]] == [
        "page-002.png",
        "page-001.png",
    ]
    for entry in data["files"]:
        _assert_valid_png(Path(entry["path"]), width=entry["width_px"], height=entry["height_px"])


def test_pages_custom_dpi_changes_pixel_size(cli, samples: Path, tmp_path: Path, validate_envelope):
    low = cli(
        "pages",
        str(samples / "single.pdf"),
        "--pages",
        "1",
        "--dpi",
        "72",
        "--out",
        str(tmp_path / "low"),
        "--format",
        "json",
    )
    high = cli(
        "pages",
        str(samples / "single.pdf"),
        "--pages",
        "1",
        "--dpi",
        "150",
        "--out",
        str(tmp_path / "high"),
        "--format",
        "json",
    )
    assert low.code == 0 and high.code == 0
    low_entry = validate_envelope(low.json())["data"]["files"][0]
    high_entry = validate_envelope(high.json())["data"]["files"][0]
    _assert_valid_png(
        Path(low_entry["path"]), width=low_entry["width_px"], height=low_entry["height_px"]
    )
    _assert_valid_png(
        Path(high_entry["path"]), width=high_entry["width_px"], height=high_entry["height_px"]
    )
    assert low_entry["width_px"] < high_entry["width_px"]
    assert low_entry["width_px"] == 595


@pytest.mark.parametrize("dpi", ["0", "-5", "10", "1000", "abc"])
def test_pages_invalid_dpi_is_usage_error(
    cli, samples: Path, tmp_path: Path, validate_envelope, dpi
):
    result = cli(
        "pages",
        str(samples / "single.pdf"),
        "--dpi",
        dpi,
        "--out",
        str(tmp_path / "dpi"),
        "--format",
        "json",
    )
    assert result.code == 2
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "pages"
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 2
    assert envelope["error"]["hint"]


def test_pages_invalid_page_range_is_usage_error(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    result = cli(
        "pages",
        str(samples / "sample.pdf"),
        "--pages",
        "99",
        "--out",
        str(tmp_path / "o"),
        "--format",
        "json",
    )
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 2
    assert envelope["error"]["next"]


def test_pages_encrypted_pdf(cli, samples: Path, tmp_path: Path, validate_envelope):
    missing = cli(
        "pages",
        str(samples / "encrypted.pdf"),
        "--out",
        str(tmp_path / "no-pw"),
        "--format",
        "json",
    )
    assert missing.code == 3
    assert validate_envelope(missing.json())["error"]["code"] == 3

    wrong = cli(
        "pages",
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

    ok = cli(
        "pages",
        str(samples / "encrypted.pdf"),
        "--password",
        "rahasia",
        "--out",
        str(tmp_path / "ok"),
        "--format",
        "json",
    )
    assert ok.code == 0, ok.stderr
    assert PASSWORD not in ok.stdout
    assert PASSWORD not in ok.stderr


@pytest.mark.parametrize(
    ("filename", "expected_code"),
    [
        ("corrupt.pdf", 3),
        ("notes.txt", 3),
        ("sample.docx", 5),
        ("missing.pdf", 2),
    ],
)
def test_pages_error_codes(
    cli, samples: Path, tmp_path: Path, validate_envelope, filename, expected_code
):
    result = cli(
        "pages",
        str(samples / filename),
        "--out",
        str(tmp_path / "err"),
        "--format",
        "json",
    )
    assert result.code == expected_code
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "pages"
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == expected_code
    assert envelope["error"]["hint"]
    if expected_code != 2:
        assert envelope["error"]["next"]


def test_pages_markdown_lists_paths(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "md"
    result = cli("pages", str(samples / "single.pdf"), "--pages", "1", "--out", str(out))
    assert result.code == 0, result.stderr
    assert "doreader pages" in result.stdout
    assert "page-001.png" in result.stdout
    assert "150 DPI" in result.stdout


def test_pages_deterministic(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "det"
    first = cli(
        "pages", str(samples / "tables.pdf"), "--pages", "3", "--out", str(out), "--format", "json"
    )
    png = out / "page-003.png"
    first_bytes = png.read_bytes()
    second = cli(
        "pages", str(samples / "tables.pdf"), "--pages", "3", "--out", str(out), "--format", "json"
    )
    assert first.code == 0 and second.code == 0
    assert first.stdout == second.stdout
    assert png.read_bytes() == first_bytes


def test_pages_does_not_write_outside_out(cli, samples: Path, tmp_path: Path):
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    out = tmp_path / "only-out"
    result = run_cli(
        "pages",
        str(samples / "single.pdf"),
        "--pages",
        "1",
        "--out",
        str(out),
        "--format",
        "json",
        cwd=workdir,
    )
    assert result.code == 0, result.stderr
    assert list(workdir.iterdir()) == []
    assert sorted(p.name for p in out.rglob("*") if p.is_file()) == ["page-001.png"]
