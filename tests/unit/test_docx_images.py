"""Unit tests for DOCX image extraction limits, OCR and writer safety (E6)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from doreader.detect import detect_file
from doreader.docx import images as docx_images_module
from doreader.docx.common import open_docx
from doreader.docx.images import (
    DocxImage,
    DocxImageCollector,
    DocxImageOccurrence,
    DocxImagesResult,
    image_filename,
    write_docx_images,
)
from doreader.ocr import OcrBackend
from doreader.ocr import service as ocr_service


class FakeOcrBackend(OcrBackend):
    name = "fake"
    dist = "fake-ocr"

    def __init__(self, *, text: str = "Teks OCR palsu") -> None:
        self.text = text
        self.calls: list[tuple[Any, str]] = []
        self.error: Exception | None = None

    def available(self) -> bool:
        return True

    def languages(self) -> list[str]:
        return ["id", "en"]

    def recognize(self, image: Any, lang: str = "id+en") -> dict[str, Any]:
        self.calls.append((image, lang))
        if self.error is not None:
            raise self.error
        return {"text": self.text, "confidence": 0.8}


def test_docx_image_filename_sanitizes_extension():
    assert image_filename(1, "png") == "image-001.png"
    assert image_filename(12, "JPEG") == "image-012.jpeg"
    assert image_filename(3, "../../evil") == "image-003.bin"
    assert image_filename(4, "p/ng") == "image-004.bin"


def test_docx_image_collector_enforces_limits(samples: Path):
    detection = detect_file(samples / "images.docx")
    opened = open_docx(detection)
    try:
        limited = DocxImageCollector(opened, max_images=1).collect_document()
        skipped = DocxImageCollector(opened, max_image_bytes=200).collect_document()
    finally:
        opened.close()
    assert len(limited.images) == 1
    assert any("Batas 1 gambar unik" in warning for warning in limited.warnings)
    # image-001.png (113 B) and image-003.png (149 B) fit; image-002.jpg (660 B) is skipped.
    assert [image.alt for image in skipped.images] == ["Logo merah", "Foto tabel"]
    assert [image.file for image in skipped.images] == ["image-001.png", "image-002.png"]
    assert any("melebihi batas 200 byte" in warning for warning in skipped.warnings)


def test_docx_write_images_removes_stale_files_and_is_deterministic(
    samples: Path, tmp_path: Path
):
    detection = detect_file(samples / "images.docx")
    opened = open_docx(detection)
    try:
        result = DocxImageCollector(opened).collect_document()
    finally:
        opened.close()
    target = tmp_path / "images"
    target.mkdir()
    (target / "image-999.png").write_bytes(b"stale")
    (target / "images.json").write_text("{}", encoding="utf-8")
    written = write_docx_images(target, result, sections=1)
    assert sorted(path.name for path in target.iterdir()) == [
        "image-001.png",
        "image-002.jpg",
        "image-003.png",
        "images.json",
    ]
    assert written.images_json is not None
    snapshot = {path.name: path.read_bytes() for path in target.iterdir()}
    second = write_docx_images(target, result, sections=1)
    assert second.entries == written.entries
    assert {path.name: path.read_bytes() for path in target.iterdir()} == snapshot


def test_docx_write_images_keeps_malicious_extension_inside_target(tmp_path: Path):
    target = tmp_path / "safe" / "images"
    data = b"not-a-real-image"
    image = DocxImage(
        index=1,
        file="original",
        ext="../../evil",
        data=data,
        width=0,
        height=0,
        sha256="a" * 64,
        alt="Aman",
        anchor={"section": 1, "paragraph": 1, "cell_path": []},
        source_part="word/media/../../evil.png",
    )
    occurrence = DocxImageOccurrence(
        image_index=1,
        file="original",
        sha256=image.sha256,
        anchor=dict(image.anchor),
        alt="Aman",
    )
    image.occurrences.append(occurrence)
    result = DocxImagesResult(
        images=[image],
        occurrences=[occurrence],
        embedded_objects=[],
        warnings=[],
        sections=1,
    )
    written = write_docx_images(target, result, sections=1)
    assert written.image_paths == [(target / "image-001.bin").resolve()]
    assert (target / "image-001.bin").read_bytes() == data
    assert sorted(path.name for path in target.iterdir()) == [
        "image-001.bin",
        "images.json",
    ]
    assert not (tmp_path / "safe" / "evil").exists()
    assert not (tmp_path / "evil").exists()


def test_docx_images_ocr_attaches_text_to_manifest(
    monkeypatch, samples: Path, tmp_path: Path
):
    backend = FakeOcrBackend(text="Halo dari gambar")
    monkeypatch.setattr(ocr_service, "select_backend", lambda: backend)
    detection = detect_file(samples / "images.docx")
    output = docx_images_module.run_images_command(
        detection,
        pages_spec=None,
        out_dir=str(tmp_path / "ocr"),
        ocr_images=True,
        lang="ind+eng",
    )
    assert output.status == "ok"
    assert output.warnings == []
    data = output.data
    assert data["count"] == 3
    assert data["ocr"] == {
        "enabled": True,
        "available": True,
        "backend": "fake",
        "lang": "id+en",
        "languages": ["id", "en"],
    }
    assert len(backend.calls) == 3
    assert all(lang == "id+en" for _image, lang in backend.calls)
    for entry in data["images"]:
        assert entry["text"] == "Halo dari gambar"
        assert entry["ocr"]["text"] == "Halo dari gambar"
        assert entry["ocr"]["backend"] == "fake"
        assert entry["ocr"]["confidence"] == 0.8
        for occurrence in entry["occurrences"]:
            assert occurrence["text"] == "Halo dari gambar"

    manifest = json.loads((tmp_path / "ocr" / "images" / "images.json").read_text("utf-8"))
    assert manifest["ocr"] == data["ocr"]
    assert manifest["images"][0]["text"] == "Halo dari gambar"
    assert manifest["images"][0]["ocr"]["backend"] == "fake"


def test_docx_images_ocr_failure_warns_without_failing(
    monkeypatch, samples: Path, tmp_path: Path
):
    backend = FakeOcrBackend()
    backend.error = RuntimeError("backend mati")
    monkeypatch.setattr(ocr_service, "select_backend", lambda: backend)
    detection = detect_file(samples / "images.docx")
    output = docx_images_module.run_images_command(
        detection,
        pages_spec=None,
        out_dir=str(tmp_path / "ocr-fail"),
        ocr_images=True,
        lang="id+en",
    )
    assert output.status == "ok"
    assert any("OCR gambar" in warning for warning in output.warnings)
    data = output.data
    assert data["count"] == 3
    assert data["ocr"]["available"] is True
    assert all(entry["text"] is None for entry in data["images"])
    assert (tmp_path / "ocr-fail" / "images" / "images.json").is_file()
