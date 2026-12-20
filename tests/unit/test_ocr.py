"""Unit tests for OCR backends, language parsing, cache and read integration (E4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from doreader.detect import detect_file
from doreader.ocr import (
    BACKEND_ENV,
    CACHE_FILENAME,
    OcrBackend,
    OcrCache,
    RapidOcrBackend,
    TesseractBackend,
    backend_report,
    make_cache_key,
    normalize_language_spec,
    parse_language_spec,
    recognize_image,
    select_backend,
    validate_languages,
)
from doreader.ocr import tesseract_backend as tesseract_module
from doreader.pipeline import bundle as bundle_module
from doreader.result import MissingDependencyError, UsageError

from doreader import doctor


class FakeBackend(OcrBackend):
    name = "fake"
    dist = "fake-ocr"

    def __init__(self, *, available: bool = True, languages: list[str] | None = None):
        self._available = available
        self._languages = languages if languages is not None else ["id", "en"]
        self.calls: list[tuple[Any, str]] = []
        self.result: dict[str, Any] = {"text": "Hasil OCR palsu untuk halaman.", "confidence": 0.9}
        self.error: Exception | None = None

    def available(self) -> bool:
        return self._available

    def languages(self) -> list[str]:
        return list(self._languages) if self._available else []

    def recognize(self, image: Any, lang: str = "id+en") -> dict[str, Any]:
        self.calls.append((image, lang))
        if self.error is not None:
            raise self.error
        return dict(self.result)


def test_parse_language_spec_accepts_id_en_combinations_and_aliases():
    assert parse_language_spec("id") == ["id"]
    assert parse_language_spec("en") == ["en"]
    assert parse_language_spec("id+en") == ["id", "en"]
    assert parse_language_spec("id+id+en") == ["id", "en"]
    assert parse_language_spec("ind+eng") == ["id", "en"]
    assert normalize_language_spec(" ENG + ind ") == "en+id"


@pytest.mark.parametrize("spec", ["", "   ", "id++en", "+id", "id+", "id+english", "i"])
def test_parse_language_spec_rejects_invalid_syntax(spec: str):
    with pytest.raises(UsageError) as info:
        parse_language_spec(spec)
    assert info.value.code == 2
    assert info.value.hint


def test_select_backend_priority_and_env_override(monkeypatch):
    monkeypatch.delenv(BACKEND_ENV, raising=False)
    monkeypatch.setattr(RapidOcrBackend, "available", lambda self: True)
    monkeypatch.setattr(TesseractBackend, "available", lambda self: True)
    assert select_backend().name == "rapidocr"
    assert select_backend("rapidocr").name == "rapidocr"
    assert select_backend("tesseract").name == "tesseract"

    monkeypatch.setattr(RapidOcrBackend, "available", lambda self: False)
    assert select_backend("auto").name == "tesseract"
    assert select_backend("rapidocr") is None

    monkeypatch.setattr(TesseractBackend, "available", lambda self: False)
    assert select_backend("auto") is None

    monkeypatch.setattr(RapidOcrBackend, "available", lambda self: True)
    monkeypatch.setenv(BACKEND_ENV, "none")
    assert select_backend() is None
    monkeypatch.setenv(BACKEND_ENV, "aneh")
    with pytest.raises(UsageError) as info:
        select_backend()
    assert info.value.code == 2
    assert BACKEND_ENV in info.value.message


def test_validate_languages_normalizes_and_rejects_unsupported():
    backend = FakeBackend(languages=["id", "en"])
    codes, normalized = validate_languages(backend, "ind+eng")
    assert codes == ["id", "en"]
    assert normalized == "id+en"
    with pytest.raises(UsageError) as info:
        validate_languages(backend, "fr")
    assert info.value.code == 2
    assert info.value.details["supported"] == ["en", "id"]
    assert "id" in info.value.hint


def test_recognize_image_normalizes_and_wraps_backend_errors():
    backend = FakeBackend()
    backend.result = {"text": "  halo\u00a0 dunia  \n", "confidence": 1.2}
    assert recognize_image(backend, object(), "id+en") == {
        "text": "halo dunia",
        "confidence": 1.0,
    }
    backend.result = {"text": "teks", "confidence": "bukan angka"}
    assert recognize_image(backend, object(), "id")["confidence"] == 0.0

    backend.error = RuntimeError("model rusak")
    with pytest.raises(MissingDependencyError) as info:
        recognize_image(backend, object(), "id")
    assert info.value.code == 5
    assert "requirements-ocr.txt" in info.value.hint
    assert info.value.details == {"backend": "fake"}


def test_cache_key_depends_on_sha_page_and_params():
    base = dict(sha256="a" * 64, page=1, dpi=300, lang="id+en", backend="rapidocr")
    key = make_cache_key(**base)
    assert key == make_cache_key(**base)
    assert len(key) == 32
    for field, value in (
        ("sha256", "b" * 64),
        ("page", 2),
        ("dpi", 200),
        ("lang", "id"),
        ("backend", "tesseract"),
    ):
        changed = dict(base)
        changed[field] = value
        assert make_cache_key(**changed) != key


def test_cache_roundtrip_is_confined_to_out_dir(tmp_path: Path):
    directory = tmp_path / "cache-out"
    cache = OcrCache(directory)
    assert not cache.path.exists()
    key = make_cache_key(sha256="c" * 64, page=1, dpi=300, lang="id+en", backend="fake")
    entry = {"page": 1, "text": "Halo dunia", "confidence": 0.95, "duration_ms": 12}
    cache.set(key, entry)
    assert not cache.path.exists()
    cache.save()
    assert cache.path == directory.resolve() / CACHE_FILENAME
    assert cache.path.is_file()

    reloaded = OcrCache(directory)
    assert reloaded.get(key)["text"] == "Halo dunia"
    assert reloaded.get("missing") is None

    cache.path.write_text("{bukan json", encoding="utf-8")
    broken = OcrCache(directory)
    assert broken.get(key) is None


def test_tesseract_language_mapping_and_probe(monkeypatch):
    monkeypatch.setattr(tesseract_module, "_module_available", lambda: True)
    monkeypatch.setattr(tesseract_module, "tesseract_binary", lambda: None)
    no_binary = TesseractBackend()
    assert no_binary.available() is False
    assert no_binary.languages() == []

    monkeypatch.setattr(tesseract_module, "tesseract_binary", lambda: "/usr/bin/tesseract")
    monkeypatch.setattr(
        tesseract_module,
        "tesseract_raw_languages",
        lambda binary: ["eng", "ind"],
    )
    with_binary = TesseractBackend()
    assert with_binary.available() is True
    assert with_binary.languages() == ["en", "id"]


def test_backend_report_includes_languages(monkeypatch):
    monkeypatch.setattr(RapidOcrBackend, "available", lambda self: True)
    monkeypatch.setattr(tesseract_module, "_module_available", lambda: True)
    monkeypatch.setattr(tesseract_module, "tesseract_binary", lambda: "/bin/tesseract")
    monkeypatch.setattr(
        tesseract_module,
        "tesseract_raw_languages",
        lambda binary: ["eng", "ind", "osd"],
    )
    report = backend_report()
    by_name = {entry["name"]: entry for entry in report}
    assert by_name["rapidocr"]["languages"] == ["id", "en"]
    assert by_name["rapidocr"]["is_default"] is True
    assert by_name["tesseract"]["binary"] == "/bin/tesseract"
    assert by_name["tesseract"]["languages"] == ["en", "id", "osd"]


def test_doctor_reports_languages_for_installed_backends(monkeypatch):
    out = doctor.collect_doctor()
    # Real environment: languages must be exposed consistently with availability.
    rapid = next(b for b in out.data["ocr"]["backends"] if b["name"] == "rapidocr")
    if rapid["usable"]:
        assert rapid["languages"] == ["id", "en"]
    else:
        assert rapid["languages"] == []


def test_read_ocr_never_never_calls_backend(monkeypatch, samples: Path, tmp_path: Path):
    detection = detect_file(samples / "scan.pdf")

    def must_not_be_called(*args: Any, **kwargs: Any):
        raise AssertionError("backend OCR tidak boleh dipanggil saat --ocr never")

    monkeypatch.setattr(bundle_module, "select_backend", must_not_be_called)
    monkeypatch.setattr("doreader.pdf.ocr.run_ocr_pages", must_not_be_called)
    monkeypatch.setattr("doreader.pdf.ocr.recognize_image", must_not_be_called)

    bundle = tmp_path / "never"
    output = bundle_module.run_read_command(
        detection,
        pages_spec=None,
        out_dir=str(bundle),
        ocr_mode="never",
        lang="id+en",
        tables_enabled=False,
        images_enabled=False,
        max_chars=40000,
        password=None,
    )
    assert output.status == "ok"
    assert output.data["ocr_pages"] == []
    assert output.data["outputs"]["ocr"] is None
    assert not (bundle / "ocr.json").exists()
    assert not (bundle / CACHE_FILENAME).exists()
    assert any("--ocr never" in warning for warning in output.warnings)
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "<!-- page: 1 -->" in content
    assert "<!-- source:" not in content


def test_read_auto_uses_fake_backend_for_scan_pages_and_cache(
    monkeypatch, samples: Path, tmp_path: Path
):
    detection = detect_file(samples / "hybrid.pdf")
    backend = FakeBackend()
    monkeypatch.setattr(bundle_module, "select_backend", lambda: backend)

    bundle = tmp_path / "hybrid-fake"
    first = bundle_module.run_read_command(
        detection,
        pages_spec=None,
        out_dir=str(bundle),
        ocr_mode="auto",
        lang="id+en",
        tables_enabled=False,
        images_enabled=False,
        max_chars=40000,
        password=None,
    )
    assert first.status == "ok"
    assert first.data["ocr_pages"] == [3]
    assert len(backend.calls) == 1
    assert backend.calls[0][1] == "id+en"

    ocr_json_path = Path(first.data["outputs"]["ocr"])
    assert ocr_json_path == (bundle / "ocr.json").resolve()
    payload = json.loads(ocr_json_path.read_text(encoding="utf-8"))
    assert [entry["source"] for entry in payload["pages"]] == [
        "text-layer",
        "text-layer",
        "ocr",
    ]
    assert [entry["page"] for entry in payload["pages"]] == [1, 2, 3]
    assert payload["pages"][0]["confidence"] is None
    assert payload["pages"][2]["backend"] == "fake"
    assert payload["pages"][2]["confidence"] == 0.9
    assert payload["pages"][2]["text"] == "Hasil OCR palsu untuk halaman."
    assert payload["ocr_mode"] == "auto"

    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "<!-- source: text-layer -->" in content
    assert "<!-- source: ocr (fake, confidence: 0.90) -->" in content
    assert "Hasil OCR palsu untuk halaman." in content
    assert "Halaman pertama laporan hibrida" in content
    assert (bundle / CACHE_FILENAME).is_file()

    # Second run uses the cache: backend.recognize is not called again.
    second = bundle_module.run_read_command(
        detection,
        pages_spec=None,
        out_dir=str(bundle),
        ocr_mode="auto",
        lang="id+en",
        tables_enabled=False,
        images_enabled=False,
        max_chars=40000,
        password=None,
    )
    assert second.status == "ok"
    assert len(backend.calls) == 1
    assert json.loads(Path(second.data["outputs"]["ocr"]).read_text(encoding="utf-8"))[
        "pages"
    ][2]["cached"] is True

    # --ocr force processes every selected page (still using cache where present).
    forced_backend = FakeBackend()
    monkeypatch.setattr(bundle_module, "select_backend", lambda: forced_backend)
    forced = bundle_module.run_read_command(
        detection,
        pages_spec=None,
        out_dir=str(tmp_path / "forced-fake"),
        ocr_mode="force",
        lang="id+en",
        tables_enabled=False,
        images_enabled=False,
        max_chars=40000,
        password=None,
    )
    assert forced.status == "ok"
    assert forced.data["ocr_pages"] == [1, 2, 3]
    assert len(forced_backend.calls) == 3


def test_read_auto_without_backend_keeps_text_layer_and_warns(
    monkeypatch, samples: Path, tmp_path: Path
):
    detection = detect_file(samples / "hybrid.pdf")
    monkeypatch.setattr(bundle_module, "select_backend", lambda: None)
    output = bundle_module.run_read_command(
        detection,
        pages_spec=None,
        out_dir=str(tmp_path / "no-backend"),
        ocr_mode="auto",
        lang="id+en",
        tables_enabled=False,
        images_enabled=False,
        max_chars=40000,
        password=None,
    )
    assert output.status == "ok"
    assert output.data["outputs"]["ocr"] is None
    assert output.data["ocr_pages"] == []
    assert any("backend OCR tidak tersedia" in warning for warning in output.warnings)
    assert "pip install -r requirements-ocr.txt" in output.next
    content = (tmp_path / "no-backend" / "content.md").read_text(encoding="utf-8")
    assert "Halaman pertama laporan hibrida" in content
    assert "Halaman ketiga" not in content
