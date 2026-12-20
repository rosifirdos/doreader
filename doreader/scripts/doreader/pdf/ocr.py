"""PDF OCR pipeline: render pages, run OCR backend, cache results, write ocr.json."""

from __future__ import annotations

import io
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..ocr import (
    BACKEND_ENV,
    DEFAULT_OCR_DPI,
    DEFAULT_OCR_LANG,
    MAX_OCR_DPI,
    MIN_OCR_DPI,
    OCR_INSTALL_COMMAND,
    OcrBackend,
    OcrCache,
    backend_report,
    make_cache_key,
    normalize_language_spec,
    parse_language_spec,
    recognize_image,
    select_backend,
    validate_languages,
)
from ..result import CommandOutput, MissingDependencyError, UsageError
from ..util.pages import format_page_list, format_page_spec, parse_page_spec
from ..util.paths import default_out_dir
from ..util.slug import slugify
from .common import (
    corrupt_pdf_error,
    ensure_pdf_document,
    open_pdf,
    require_pymupdf,
    with_markdown_notices,
)

OCR_JSON_FILENAME = "ocr.json"
LOW_CONFIDENCE_THRESHOLD = 0.6
MAX_PAGES_CACHE_NOTE = "Cache OCR disimpan di folder output (.ocr-cache.json)."


@dataclass
class OcrPageResult:
    """OCR (or text-layer) result for one PDF page."""

    page: int
    text: str
    confidence: float | None
    source: str = "ocr"  # "ocr" | "text-layer"
    backend: str | None = None
    lang: str | None = None
    cached: bool = False
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "source": self.source,
            "text": self.text,
            "confidence": self.confidence,
            "backend": self.backend,
            "lang": self.lang,
            "cached": self.cached,
            "duration_ms": self.duration_ms,
        }


@dataclass
class OcrRunResult:
    backend: str
    languages: list[str]
    lang: str
    dpi: int
    pages_total: int
    pages: list[int]
    results: list[OcrPageResult]
    warnings: list[str] = field(default_factory=list)
    repaired: bool = False
    cache_hits: int = 0
    cache_misses: int = 0


def make_text_layer_result(page: int, text: str) -> OcrPageResult:
    """Entry recorded in ``ocr.json`` for a page read from the PDF text layer."""

    return OcrPageResult(
        page=page,
        text=text,
        confidence=None,
        source="text-layer",
        backend=None,
        lang=None,
        cached=False,
        duration_ms=0,
    )


def source_marker(entry: OcrPageResult) -> str:
    """Markdown/HTML comment describing where a page's text came from."""

    if entry.source == "ocr":
        confidence = entry.confidence if entry.confidence is not None else 0.0
        return f"<!-- source: ocr ({entry.backend or 'ocr'}, confidence: {confidence:.2f}) -->"
    return "<!-- source: text-layer -->"


def render_ocr_page_block(entry: OcrPageResult) -> str:
    """Render one page block with source marker (used by ``ocr`` markdown output)."""

    lines = [f"<!-- page: {entry.page} -->", source_marker(entry)]
    if entry.text:
        lines.append(entry.text)
    lines.append("<!-- /page -->")
    return "\n".join(lines)


def validate_ocr_dpi(dpi: int) -> int:
    if not isinstance(dpi, int) or dpi < MIN_OCR_DPI or dpi > MAX_OCR_DPI:
        raise UsageError(
            f"--dpi harus berupa bilangan bulat antara {MIN_OCR_DPI} dan {MAX_OCR_DPI}: {dpi!r}.",
            hint=f"Contoh: --dpi {DEFAULT_OCR_DPI}.",
            next=["doreader ocr --help"],
        )
    return dpi


def _render_page_image(page: Any, dpi: int) -> Any:
    from PIL import Image

    pixmap = page.get_pixmap(dpi=dpi)
    png_bytes = pixmap.tobytes("png")
    with Image.open(io.BytesIO(png_bytes)) as image:
        return image.convert("RGB")


def missing_backend_error(detection: Detection | None = None) -> MissingDependencyError:
    details: dict[str, Any] = {"backends": backend_report()}
    override = os.environ.get(BACKEND_ENV)
    if override:
        details["env_override"] = {BACKEND_ENV: override}
    return MissingDependencyError(
        "Backend OCR tidak tersedia; dibutuhkan RapidOCR (default) atau Tesseract (opsional).",
        hint=(
            f"Pasang backend OCR: {OCR_INSTALL_COMMAND} (RapidOCR, offline), "
            "lalu verifikasi dengan 'doreader doctor'."
        ),
        next=[OCR_INSTALL_COMMAND, "doreader doctor"],
        details=details,
    )


def _select_or_raise() -> OcrBackend:
    backend = select_backend()
    if backend is None:
        raise missing_backend_error()
    return backend


def _validate_selected_pages(pages: list[int], page_count: int) -> list[int]:
    selected: list[int] = []
    seen: set[int] = set()
    for page in pages:
        if not isinstance(page, int) or page < 1 or page > page_count:
            raise UsageError(
                f"Halaman {page} di luar jangkauan: dokumen memiliki {page_count} halaman.",
                hint=f"Gunakan nomor halaman 1-{page_count}.",
            )
        if page not in seen:
            seen.add(page)
            selected.append(page)
    return selected


def run_ocr_pages(
    detection: Detection,
    *,
    pages_spec: str | None = None,
    pages: list[int] | None = None,
    lang: str = DEFAULT_OCR_LANG,
    out_dir: str | Path,
    password: str | None = None,
    force: bool = False,
    dpi: int = DEFAULT_OCR_DPI,
    command: str = "ocr",
    backend: OcrBackend | None = None,
) -> OcrRunResult:
    """OCR selected PDF pages with caching; opens/authenticates the PDF itself."""

    dpi = validate_ocr_dpi(dpi)
    parse_language_spec(lang)
    if backend is None:
        backend = _select_or_raise()

    target = Path(out_dir).expanduser().resolve()
    require_pymupdf()
    opened = open_pdf(detection, command=command, password=password)
    try:
        ensure_pdf_document(opened, command=command)
        doc = opened.doc
        try:
            page_count = int(doc.page_count)
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        if pages is not None:
            selected = _validate_selected_pages(list(pages), page_count)
        else:
            try:
                selected = parse_page_spec(pages_spec, page_count)
            except UsageError as exc:
                if not exc.next and page_count:
                    exc.next = [f'doreader {command} "{detection.path}" --pages 1-{page_count}']
                raise

        _language_codes, lang_norm = validate_languages(backend, lang)
        supported_languages = backend.languages()
        cache = OcrCache(target)
        results: list[OcrPageResult] = []
        warnings: list[str] = []
        cache_hits = 0
        cache_misses = 0

        for number in selected:
            key = make_cache_key(
                sha256=detection.sha256,
                page=number,
                dpi=dpi,
                lang=lang_norm,
                backend=backend.name,
            )
            cached_entry = None if force else cache.get(key)
            if cached_entry is not None:
                text = str(cached_entry.get("text", ""))
                try:
                    confidence = round(float(cached_entry.get("confidence", 0.0)), 4)
                except (TypeError, ValueError):
                    confidence = 0.0
                try:
                    duration_ms = int(cached_entry.get("duration_ms", 0))
                except (TypeError, ValueError):
                    duration_ms = 0
                cached = True
                cache_hits += 1
            else:
                started = time.perf_counter()
                try:
                    page = doc[number - 1]
                    image = _render_page_image(page, dpi)
                except Exception:  # noqa: BLE001 - PyMuPDF/render failure -> exit 3
                    raise corrupt_pdf_error(detection) from None
                recognized = recognize_image(backend, image, lang_norm)
                text = str(recognized["text"])
                confidence = float(recognized["confidence"])
                duration_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
                cache.set(
                    key,
                    {
                        "page": number,
                        "text": text,
                        "confidence": confidence,
                        "backend": backend.name,
                        "lang": lang_norm,
                        "dpi": dpi,
                        "duration_ms": duration_ms,
                    },
                )
                cached = False
                cache_misses += 1

            if not text.strip():
                warnings.append(f"OCR tidak menemukan teks pada halaman {number}.")
            elif confidence is not None and confidence < LOW_CONFIDENCE_THRESHOLD:
                warnings.append(
                    f"Confidence OCR rendah pada halaman {number} ({confidence:.2f}); "
                    "verifikasi visual dengan 'doreader pages'."
                )
            results.append(
                OcrPageResult(
                    page=number,
                    text=text,
                    confidence=confidence,
                    source="ocr",
                    backend=backend.name,
                    lang=lang_norm,
                    cached=cached,
                    duration_ms=duration_ms,
                )
            )
        cache.save()
        return OcrRunResult(
            backend=backend.name,
            languages=list(supported_languages),
            lang=lang_norm,
            dpi=dpi,
            pages_total=page_count,
            pages=list(selected),
            results=results,
            warnings=warnings,
            repaired=opened.repaired,
            cache_hits=cache_hits,
            cache_misses=cache_misses,
        )
    finally:
        opened.close()


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def build_ocr_payload(
    *,
    command: str,
    detection: Detection,
    backend: str,
    languages: list[str],
    lang: str,
    dpi: int,
    pages_total: int,
    pages_selected: list[int],
    entries: list[OcrPageResult],
    warnings: list[str],
    ocr_mode: str | None = None,
) -> dict[str, Any]:
    """Build the ``ocr.json`` contract (also reused by ``read --ocr``)."""

    confidences = [entry.confidence for entry in entries if entry.confidence is not None]
    confidence_avg = (
        round(sum(confidences) / len(confidences), 4) if confidences else None
    )
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "command": command,
        "status": "ok",
        "format": "pdf",
        "source": detection.to_source().to_dict(),
        "backend": backend,
        "languages": list(languages),
        "lang": lang,
        "dpi": dpi,
        "pages_total": pages_total,
        "pages_selected": list(pages_selected),
        "count": len(entries),
        "confidence_avg": confidence_avg,
        "pages": [entry.to_dict() for entry in entries],
        "warnings": list(warnings),
    }
    if ocr_mode is not None:
        payload["ocr_mode"] = ocr_mode
    return payload


def render_ocr_markdown(
    data: dict[str, Any],
    *,
    body: str,
    source_name: str | None = None,
) -> str:
    label = source_name or data.get("source_name") or "dokumen"
    lines = [
        f'doreader ocr - "{label}" (PDF, {data["pages_total"]} halaman)',
        f"Backend  : {data['backend']}",
        f"Bahasa   : {data['lang']}",
        f"DPI      : {data['dpi']}",
    ]
    if data.get("confidence_avg") is not None:
        lines.append(f"Confidence rata-rata: {data['confidence_avg']:.2f}")
    lines.append(f"Artefak  : {data['ocr_json']}")
    return "\n".join(lines) + "\n\n" + body


def run_ocr_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    lang: str,
    out_dir: str | None,
    force: bool,
    dpi: int = DEFAULT_OCR_DPI,
    password: str | None = None,
) -> CommandOutput:
    """Handler for ``doreader ocr <file>`` (PDF scan/hybrid)."""

    dpi = validate_ocr_dpi(dpi)
    parse_language_spec(lang)
    target = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )
    result = run_ocr_pages(
        detection,
        pages_spec=pages_spec,
        lang=lang,
        out_dir=target,
        password=password,
        force=force,
        dpi=dpi,
        command="ocr",
    )
    target.mkdir(parents=True, exist_ok=True)
    ocr_json_path = target / OCR_JSON_FILENAME

    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    if result.repaired:
        warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
    for warning in result.warnings:
        if warning not in warnings:
            warnings.append(warning)

    payload = build_ocr_payload(
        command="ocr",
        detection=detection,
        backend=result.backend,
        languages=result.languages,
        lang=result.lang,
        dpi=result.dpi,
        pages_total=result.pages_total,
        pages_selected=result.pages,
        entries=result.results,
        warnings=warnings,
    )
    _write_json(ocr_json_path, payload)

    body = "\n\n".join(render_ocr_page_block(entry) for entry in result.results)
    next_steps = [
        f'doreader read "{detection.path}" --out "{target}" '
        f"--ocr auto --lang {result.lang}"
    ]
    if any(not entry.text.strip() for entry in result.results) or any(
        entry.confidence is not None and entry.confidence < LOW_CONFIDENCE_THRESHOLD
        for entry in result.results
    ):
        page_spec = format_page_spec(result.pages)
        next_steps.append(
            f'doreader pages "{detection.path}" --pages {page_spec} --dpi 150 '
            f'--out "{target / "pages"}"'
        )

    data: dict[str, Any] = {
        "format": "pdf",
        "backend": result.backend,
        "languages": result.languages,
        "lang": result.lang,
        "dpi": result.dpi,
        "pages_total": result.pages_total,
        "pages": result.pages,
        "count": len(result.results),
        "confidence_avg": payload["confidence_avg"],
        "out_dir": str(target),
        "ocr_json": str(ocr_json_path),
        "cached_pages": result.cache_hits,
        "computed_pages": result.cache_misses,
        "pages_detail": [
            entry.to_dict()
            for entry in result.results
        ],
        "text": body,
    }
    markdown = with_markdown_notices(
        render_ocr_markdown(data, body=body, source_name=detection.path.name),
        warnings=warnings,
        next_steps=next_steps,
    )
    return CommandOutput(
        data=data,
        markdown=markdown,
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )


# Backwards-friendly alias used by docs/tests when formatting page ranges.
format_pages_label = format_page_list


__all__ = [
    "LOW_CONFIDENCE_THRESHOLD",
    "OCR_JSON_FILENAME",
    "OcrPageResult",
    "OcrRunResult",
    "build_ocr_payload",
    "format_pages_label",
    "make_text_layer_result",
    "missing_backend_error",
    "normalize_language_spec",
    "render_ocr_markdown",
    "render_ocr_page_block",
    "run_ocr_command",
    "run_ocr_pages",
    "source_marker",
    "validate_ocr_dpi",
]
