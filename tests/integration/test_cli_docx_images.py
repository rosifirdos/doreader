"""Integration tests: DOCX images & media (E6, FR-50..FR-54, FR-68)."""

from __future__ import annotations

import json
from pathlib import Path

from conftest import run_cli
from doreader.util.hashing import sha256_file


def _assert_in_order(text: str, *needles: str) -> None:
    cursor = 0
    for needle in needles:
        index = text.find(needle, cursor)
        assert index != -1, f"Tidak ditemukan berurutan: {needle!r}"
        cursor = index + len(needle)


def _bundle_files(bundle: Path) -> dict[str, bytes]:
    return {
        path.relative_to(bundle).as_posix(): path.read_bytes()
        for path in sorted(bundle.rglob("*"))
        if path.is_file()
    }


def test_docx_images_extract_unique_dedupe_anchors_and_manifest(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "images-out"
    result = cli(
        "images",
        str(samples / "images.docx"),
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
    assert data["format"] == "docx"
    assert data["sections"] == 1
    assert data["count"] == 3
    assert data["occurrence_count"] == 5
    assert data["out_dir"] == str((out / "images").resolve())
    assert data["images_json"] == str((out / "images" / "images.json").resolve())
    assert len(data["images"]) == 3

    first, second, third = data["images"]
    assert first["index"] == 1 and first["file"] == "image-001.png"
    assert first["format"] == "png"
    assert (first["width"], first["height"]) == (40, 20)
    assert first["alt"] == "Logo merah"
    assert first["anchor"] == {"section": 1, "paragraph": 2, "cell_path": []}
    assert first["path"] == str((out / "images" / "image-001.png").resolve())
    assert first["size_bytes"] == Path(first["path"]).stat().st_size
    assert first["sha256"] == sha256_file(first["path"])

    # Duplicate occurrence points at the same deduplicated file and records its own anchor/alt.
    assert len(first["occurrences"]) == 2
    dup_first = first["occurrences"][1]
    assert dup_first["duplicate"] is True
    assert dup_first["file"] == "image-001.png"
    assert dup_first["path"] == first["path"]
    assert dup_first["sha256"] == first["sha256"]
    assert dup_first["anchor"] == {"section": 1, "paragraph": 4, "cell_path": []}
    assert dup_first["alt"] == "Logo merah salinan"

    assert second["index"] == 2 and second["file"] == "image-002.jpg"
    assert second["format"] in {"jpg", "jpeg"}
    assert (second["width"], second["height"]) == (60, 30)
    assert second["alt"] == "Grafik hijau"
    assert second["anchor"] == {"section": 1, "paragraph": 3, "cell_path": []}
    assert second["path"] == str((out / "images" / "image-002.jpg").resolve())
    assert second["sha256"] == sha256_file(second["path"])
    assert second["occurrences"][1]["duplicate"] is True
    assert second["occurrences"][1]["file"] == "image-002.jpg"
    assert second["occurrences"][1]["path"] == second["path"]
    assert second["occurrences"][1]["anchor"] == {
        "section": 1,
        "paragraph": 5,
        "cell_path": [],
    }
    assert second["occurrences"][1]["alt"] == "Grafik hijau salinan"

    assert third["index"] == 3 and third["file"] == "image-003.png"
    assert (third["width"], third["height"]) == (80, 40)
    assert third["alt"] == "Foto tabel"
    assert third["anchor"] == {
        "section": 1,
        "paragraph": 3,
        "cell_path": [{"table": 1, "row": 1, "col": 1}],
    }
    assert third["path"] == str((out / "images" / "image-003.png").resolve())
    assert third["sha256"] == sha256_file(third["path"])

    # Only three unique image files (+ manifest); sha256 values are unique and match disk.
    written = sorted(p.name for p in (out / "images").iterdir())
    assert written == ["image-001.png", "image-002.jpg", "image-003.png", "images.json"]
    disk_hashes = {
        sha256_file(out / "images" / name)
        for name in ("image-001.png", "image-002.jpg", "image-003.png")
    }
    assert len(disk_hashes) == 3
    assert {first["sha256"], second["sha256"], third["sha256"]} == disk_hashes

    manifest = json.loads((out / "images" / "images.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.0"
    assert manifest["format"] == "docx"
    assert manifest["sections"] == 1
    assert manifest["count"] == 3
    assert manifest["occurrence_count"] == 5
    assert manifest["images"] == data["images"]
    assert manifest["occurrences"] == data["occurrences"]
    assert manifest["embedded_objects"] == data["embedded_objects"]

    # Embedded objects are only recorded, never extracted or executed.
    objects = {item["type"]: item for item in data["embedded_objects"]}
    assert set(objects) == {"chart", "ole", "smartart"}
    assert objects["chart"]["anchor"] == {
        "section": 1,
        "paragraph": 6,
        "cell_path": [],
    }
    assert objects["chart"]["alt"] == "Grafik penjualan"
    assert objects["ole"]["prog_id"] == "Excel.Sheet.12"
    assert objects["ole"]["part"] == "word/embeddings/oleObject1.bin"
    assert objects["smartart"]["alt"] == "Alur proses"
    for name in written:
        assert not name.endswith((".bin", ".emf", ".wmf"))
    assert not list(out.rglob("*.bin"))

    # Both images are readable in their declared formats.
    from PIL import Image

    with Image.open(first["path"]) as png:
        assert png.format == "PNG" and png.size == (40, 20)
    with Image.open(second["path"]) as jpeg:
        assert jpeg.format == "JPEG" and jpeg.size == (60, 30)


def test_docx_images_deterministic(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "det"
    first = cli(
        "images", str(samples / "images.docx"), "--out", str(out), "--format", "json"
    )
    assert first.code == 0, first.stderr
    snapshot = _bundle_files(out)
    second = cli(
        "images", str(samples / "images.docx"), "--out", str(out), "--format", "json"
    )
    assert second.code == 0, second.stderr
    assert first.stdout == second.stdout
    assert _bundle_files(out) == snapshot


def test_docx_read_with_images_embeds_inline_refs_and_manifest(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "bundle"
    result = cli(
        "read",
        str(samples / "images.docx"),
        "--images",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["images_requested"] is True
    assert data["counts"]["images"] == 3
    assert len(data["outputs"]["images"]) == 3
    assert Path(data["outputs"]["images_json"]).is_file()
    for image_path in data["outputs"]["images"]:
        assert Path(image_path).is_file()
        assert Path(image_path).resolve().is_relative_to((bundle / "images").resolve())

    content = (bundle / "content.md").read_text(encoding="utf-8")
    _assert_in_order(
        content,
        "# Dokumen Bergambar",
        "Gambar pertama: ![Logo merah](images/image-001.png)",
        "Gambar kedua: ![Grafik hijau](images/image-002.jpg)",
        "[Tabel 1",
        "![Foto tabel](images/image-003.png)",
        "Duplikat pertama: ![Logo merah salinan](images/image-001.png)",
        "Duplikat kedua: ![Grafik hijau salinan](images/image-002.jpg)",
        "[Diagram: Grafik penjualan]",
        "[Objek tertanam: OLE]",
        "[SmartArt: Alur proses]",
    )
    assert data["text"].strip() == content.strip()

    manifest = json.loads(Path(data["outputs"]["manifest"]).read_text(encoding="utf-8"))
    assert manifest["outputs"]["images"] == data["outputs"]["images"]
    assert manifest["outputs"]["images_json"] == data["outputs"]["images_json"]
    assert manifest["counts"]["images"] == 3
    assert manifest["images"] == data["images"]
    assert manifest["image_occurrences"] == data["image_occurrences"]
    assert manifest["embedded_objects"] == data["embedded_objects"]

    images_json = json.loads(Path(data["outputs"]["images_json"]).read_text(encoding="utf-8"))
    assert images_json["format"] == "docx"
    assert images_json["count"] == 3
    assert images_json["occurrence_count"] == 5
    assert images_json["images"] == data["images"]

    markdown_bundle = tmp_path / "markdown"
    markdown = cli("read", str(samples / "images.docx"), "--images", "--out", str(markdown_bundle))
    assert markdown.code == 0, markdown.stderr
    assert "images/ (3 gambar)" in markdown.stdout
    assert "images/image-001.png" in markdown.stdout


def test_docx_read_without_images_keeps_markers_and_no_images_dir(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "default"
    result = cli(
        "read",
        str(samples / "images.docx"),
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    data = validate_envelope(result.json())["data"]
    assert data["images_requested"] is False
    assert data["counts"]["images"] == 0
    assert data["outputs"]["images"] == []
    assert data["outputs"]["images_json"] is None
    assert data["images"] == []
    assert not (bundle / "images").exists()
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "[Gambar: Logo merah]" in content
    assert "![Logo merah]" not in content


def test_docx_without_images_succeeds_and_no_images_dir(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "no-images"
    result = cli(
        "images",
        str(samples / "minimal.docx"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["format"] == "docx"
    assert data["count"] == 0
    assert data["occurrence_count"] == 0
    assert data["images"] == []
    assert data["occurrences"] == []
    assert data["embedded_objects"] == []
    assert data["images_json"] is None
    assert not (out / "images").exists()

    markdown = cli("images", str(samples / "minimal.docx"), "--out", str(tmp_path / "md"))
    assert markdown.code == 0
    assert "Tidak ada gambar" in markdown.stdout

    bundle = tmp_path / "read-no-images"
    read = cli(
        "read",
        str(samples / "minimal.docx"),
        "--images",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert read.code == 0, read.stderr
    read_data = validate_envelope(read.json())["data"]
    assert read_data["images_requested"] is True
    assert read_data["counts"]["images"] == 0
    assert read_data["outputs"]["images"] == []
    assert read_data["outputs"]["images_json"] is None
    assert read_data["images"] == []
    assert not (bundle / "images").exists()


def test_docx_images_emf_wmf_warning_and_no_write_outside_out(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    out = tmp_path / "only-out"
    result = run_cli(
        "images",
        str(samples / "media-edge.docx"),
        "--out",
        str(out),
        "--format",
        "json",
        cwd=workdir,
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("EMF" in warning for warning in envelope["warnings"])
    assert any("WMF" in warning for warning in envelope["warnings"])
    data = envelope["data"]
    assert data["count"] == 3
    assert [item["file"] for item in data["images"]] == [
        "image-001.emf",
        "image-002.wmf",
        "image-003.png",
    ]
    assert list(workdir.iterdir()) == []
    written = sorted(
        path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file()
    )
    assert written == [
        "images/image-001.emf",
        "images/image-002.wmf",
        "images/image-003.png",
        "images/images.json",
    ]
    images_root = (out / "images").resolve()
    for entry in data["images"]:
        image_path = Path(entry["path"]).resolve()
        assert image_path.is_relative_to(images_root)
        assert image_path.is_file()
        assert entry["sha256"] == sha256_file(image_path)
    assert not list(tmp_path.rglob("evil*"))
    outside = [
        path
        for path in tmp_path.rglob("*")
        if path.is_file() and not path.resolve().is_relative_to(out.resolve())
    ]
    assert outside == []
    # Only the three declared images exist under out/images (safe.png from traversal target
    # becomes deterministic image-003.png, not its internal package name).
    assert not (out / "images" / "safe.png").exists()
    assert not (out / "images" / "image-001.png").exists()


def test_docx_read_with_images_does_not_write_outside_out(cli, samples: Path, tmp_path: Path):
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    bundle = tmp_path / "only-bundle"
    result = run_cli(
        "read",
        str(samples / "media-edge.docx"),
        "--images",
        "--out",
        str(bundle),
        "--format",
        "json",
        cwd=workdir,
    )
    assert result.code == 0, result.stderr
    assert list(workdir.iterdir()) == []
    written = sorted(
        path.relative_to(bundle).as_posix()
        for path in bundle.rglob("*")
        if path.is_file()
    )
    assert written == [
        "content.md",
        "images/image-001.emf",
        "images/image-002.wmf",
        "images/image-003.png",
        "images/images.json",
        "manifest.json",
        "meta.json",
        "tables/tables.json",
    ]
    assert not list(tmp_path.rglob("evil*"))


def test_docx_images_ocr_unavailable_warns_without_failure(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "ocr"
    result = cli(
        "images",
        str(samples / "images.docx"),
        "--out",
        str(out),
        "--ocr-images",
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("ocr-images" in warning for warning in envelope["warnings"])
    assert envelope["next"] == ["pip install -r requirements-ocr.txt"]
    data = envelope["data"]
    assert data["count"] == 3
    assert data["ocr"]["enabled"] is True
    assert data["ocr"]["available"] is False
    assert data["ocr"]["backend"] is None
    for entry in data["images"]:
        assert entry["text"] is None
        assert entry["ocr"] is None
        assert entry["occurrences"][0]["text"] is None
    manifest = json.loads((out / "images" / "images.json").read_text(encoding="utf-8"))
    assert manifest["ocr"] == data["ocr"]


def test_docx_images_pages_usage_error_and_format_errors(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    pages = cli(
        "images",
        str(samples / "images.docx"),
        "--pages",
        "1",
        "--out",
        str(tmp_path / "pages"),
        "--format",
        "json",
    )
    assert pages.code == 2
    pages_envelope = validate_envelope(pages.json())
    assert pages_envelope["error"]["code"] == 2
    assert "--pages" in pages_envelope["error"]["message"]
    assert pages_envelope["error"]["hint"]

    for filename in ("corrupt.docx", "legacy.doc"):
        failed = cli(
            "images",
            str(samples / filename),
            "--out",
            str(tmp_path / "err"),
            "--format",
            "json",
        )
        assert failed.code == 3, filename
        envelope = validate_envelope(failed.json())
        assert envelope["command"] == "images"
        assert envelope["status"] == "error"
        assert envelope["error"]["code"] == 3
        assert envelope["error"]["hint"]
        assert envelope["error"]["next"]

    # Wrong extension but DOCX contents: detected by content, warns, still succeeds.
    mismatch = cli(
        "images",
        str(samples / "fake.pdf"),
        "--out",
        str(tmp_path / "mismatch"),
        "--format",
        "json",
    )
    assert mismatch.code == 0, mismatch.stderr
    mismatch_envelope = validate_envelope(mismatch.json())
    assert mismatch_envelope["data"]["format"] == "docx"
    assert any("tidak sesuai" in warning for warning in mismatch_envelope["warnings"])
