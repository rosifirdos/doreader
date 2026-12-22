"""Integration tests: ``doreader images`` for PDF (FR-24)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import run_cli
from doreader.util.hashing import sha256_bytes, sha256_file


def test_images_extracts_unique_images_with_manifest(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "images-out"
    result = cli(
        "images",
        str(samples / "images.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "images"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    assert envelope["warnings"] == []

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["pages_total"] == 2
    assert data["pages"] == [1, 2]
    assert data["count"] == 2
    assert data["out_dir"] == str((out / "images").resolve())
    assert data["images_json"] == str((out / "images" / "images.json").resolve())
    assert len(data["images"]) == 2

    first, second = data["images"]
    assert first["index"] == 1 and first["file"] == "image-001.png"
    assert first["format"] == "png"
    assert first["width"] == 120 and first["height"] == 80
    # Same PNG appears on page 2: deduped by sha256 but page origins recorded.
    assert first["page"] == 1
    assert first["pages"] == [1, 2]
    assert first["path"] == str((out / "images" / "image-001.png").resolve())
    assert first["size_bytes"] == Path(first["path"]).stat().st_size
    assert first["sha256"] == sha256_file(first["path"])

    assert second["index"] == 2 and second["file"] == "image-002.jpeg"
    assert second["format"] in {"jpeg", "jpg"}
    assert second["width"] == 200 and second["height"] == 100
    assert second["pages"] == [1]
    assert second["path"] == str((out / "images" / "image-002.jpeg").resolve())
    assert second["sha256"] == sha256_file(second["path"])
    assert second["size_bytes"] == Path(second["path"]).stat().st_size

    # Dedupe: only 2 files, unique hashes.
    written = sorted(p.name for p in (out / "images").iterdir())
    assert written == ["image-001.png", "image-002.jpeg", "images.json"]
    raw_hashes = {
        sha256_file(out / "images" / name) for name in ("image-001.png", "image-002.jpeg")
    }
    assert len(raw_hashes) == 2
    assert first["sha256"] in raw_hashes and second["sha256"] in raw_hashes

    manifest = json.loads((out / "images" / "images.json").read_text(encoding="utf-8"))
    assert manifest["count"] == 2
    assert manifest["pages"] == [1, 2]
    assert manifest["images"] == data["images"]

    # Both files are valid images in their declared formats.
    from PIL import Image

    with Image.open(first["path"]) as png:
        assert png.format == "PNG" and png.size == (120, 80)
    with Image.open(second["path"]) as jpeg:
        assert jpeg.format == "JPEG" and jpeg.size == (200, 100)


def test_images_pages_filter(cli, samples: Path, tmp_path: Path, validate_envelope):
    out = tmp_path / "page-2"
    result = cli(
        "images",
        str(samples / "images.pdf"),
        "--pages",
        "2",
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    data = validate_envelope(result.json())["data"]
    assert data["pages"] == [2]
    assert data["count"] == 1
    entry = data["images"][0]
    assert entry["pages"] == [2]
    assert entry["page"] == 2
    assert entry["format"] == "png"
    assert entry["width"] == 120 and entry["height"] == 80
    assert not (out / "images" / "image-002.jpeg").exists()


def test_images_mixed_pdf_handles_missing_image_data(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    # mixed.pdf has a blank page, a text page and an image page.
    out = tmp_path / "mixed"
    result = cli("images", str(samples / "mixed.pdf"), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["count"] >= 1
    for entry in data["images"]:
        assert Path(entry["path"]).is_file()
        assert entry["sha256"] == sha256_file(entry["path"])


def test_images_no_images_returns_ok(cli, samples: Path, tmp_path: Path, validate_envelope):
    out = tmp_path / "none"
    result = cli("images", str(samples / "sample.pdf"), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["count"] == 0
    assert data["images"] == []
    manifest = json.loads(Path(data["images_json"]).read_text(encoding="utf-8"))
    assert manifest["count"] == 0
    assert manifest["images"] == []

    md = cli("images", str(samples / "sample.pdf"), "--out", str(tmp_path / "none-md"))
    assert md.code == 0
    assert "Tidak ada gambar" in md.stdout


def test_images_ocr_images_warns_backend_unavailable(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "ocr"
    result = cli(
        "images",
        str(samples / "images.pdf"),
        "--out",
        str(out),
        "--ocr-images",
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("ocr-images" in warning for warning in envelope["warnings"])
    assert envelope["data"]["count"] == 2


def test_images_encrypted_pdf(cli, samples: Path, tmp_path: Path, validate_envelope):
    no_pw = cli(
        "images",
        str(samples / "encrypted.pdf"),
        "--out",
        str(tmp_path / "no-pw"),
        "--format",
        "json",
    )
    assert no_pw.code == 3
    assert validate_envelope(no_pw.json())["error"]["code"] == 3

    wrong = cli(
        "images",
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
        "images",
        str(samples / "encrypted.pdf"),
        "--password",
        "rahasia",
        "--out",
        str(tmp_path / "ok"),
        "--format",
        "json",
    )
    assert ok.code == 0, ok.stderr
    assert "rahasia" not in ok.stdout
    assert "rahasia" not in ok.stderr


@pytest.mark.parametrize(
    ("filename", "expected_code"),
    [
        ("corrupt.pdf", 3),
        ("notes.txt", 3),
        ("corrupt.docx", 3),
        ("missing.pdf", 2),
    ],
)
def test_images_error_codes(
    cli, samples: Path, tmp_path: Path, validate_envelope, filename, expected_code
):
    result = cli(
        "images",
        str(samples / filename),
        "--out",
        str(tmp_path / "err"),
        "--format",
        "json",
    )
    assert result.code == expected_code
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "images"
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == expected_code
    assert envelope["error"]["hint"]
    if expected_code != 2:
        assert envelope["error"]["next"]


def test_images_deterministic(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "det"
    first = cli("images", str(samples / "images.pdf"), "--out", str(out), "--format", "json")
    snapshot = {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file()
    }
    second = cli("images", str(samples / "images.pdf"), "--out", str(out), "--format", "json")
    assert first.code == 0 and second.code == 0
    assert first.stdout == second.stdout
    assert {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file()
    } == snapshot


def test_images_does_not_write_outside_out(cli, samples: Path, tmp_path: Path):
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    out = tmp_path / "only-out"
    result = run_cli(
        "images",
        str(samples / "images.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
        cwd=workdir,
    )
    assert result.code == 0, result.stderr
    assert list(workdir.iterdir()) == []
    assert sorted(p.name for p in out.rglob("*") if p.is_file()) == [
        "image-001.png",
        "image-002.jpeg",
        "images.json",
    ]
    assert sha256_bytes((out / "images" / "image-001.png").read_bytes())
