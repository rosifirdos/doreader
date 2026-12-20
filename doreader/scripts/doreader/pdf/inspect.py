"""PDF structural inspection: pages, encryption, text layers, outline, metadata."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..detect import Detection
from ..util.pages import format_page_list
from ..util.paths import default_out_dir
from ..util.slug import slugify
from .common import (
    clean_metadata_value,
    corrupt_pdf_error,
    open_pdf,
    pdf_version,
    require_pymupdf,
)
from .metadata import parse_pdf_date
from .quality import GarbledResult, PageTextInfo, analyze_page, detect_garbled, overall_text_layer


@dataclass
class PdfInspection:
    """Structured PDF details merged into ``inspect`` data."""

    fields: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    next: list[str] = field(default_factory=list)
    garbled: GarbledResult | None = None


def _metadata_summary(info: dict[str, Any]) -> dict[str, Any]:
    created_raw = clean_metadata_value(info.get("creationDate"))
    modified_raw = clean_metadata_value(info.get("modDate"))
    return {
        "title": clean_metadata_value(info.get("title")),
        "author": clean_metadata_value(info.get("author")),
        "subject": clean_metadata_value(info.get("subject")),
        "keywords": clean_metadata_value(info.get("keywords")),
        "creator": clean_metadata_value(info.get("creator")),
        "producer": clean_metadata_value(info.get("producer")),
        "created": parse_pdf_date(created_raw) or created_raw,
        "modified": parse_pdf_date(modified_raw) or modified_raw,
    }


def _default_out_for_path(path: str) -> str:
    from pathlib import Path

    return str(default_out_dir(slugify(Path(path).stem)))


def _next_commands(path: str, *, recommended: str, has_outline: bool) -> list[str]:
    out_dir = _default_out_for_path(path)
    if recommended == "ocr":
        return [f'doreader read "{path}" --out "{out_dir}" --ocr auto --lang id+en']
    steps = [
        f'doreader read "{path}" --out "{out_dir}" --format json',
        f'doreader text "{path}" --format md',
    ]
    if has_outline:
        steps.append(f'doreader outline "{path}" --format json')
    return steps


def inspect_pdf(detection: Detection, *, password: str | None = None) -> PdfInspection:
    """Inspect a PDF: encryption, pages, text layer per page, outline, metadata summary."""

    require_pymupdf()
    opened = open_pdf(
        detection,
        command="inspect",
        password=password,
        allow_locked=True,
    )
    try:
        doc = opened.doc
        try:
            page_count = int(doc.page_count)
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        version = pdf_version(doc, detection)
        path_str = str(detection.path)

        if opened.locked:
            next_steps = [f'doreader inspect "{path_str}" --password <PASSWORD> --format json']
            return PdfInspection(
                fields={
                    "pages": page_count,
                    "encrypted": True,
                    "locked": True,
                    "repaired": opened.repaired,
                    "pdf_version": version,
                    "text_layer": None,
                    "text_layer_pages": [],
                    "pages_without_text": [],
                    "pages_partial_text": [],
                    "has_outline": None,
                    "outline_count": None,
                    "garbled": None,
                    "metadata": {},
                    "recommended": "password",
                },
                warnings=[
                    "PDF terenkripsi; struktur halaman dan teks membutuhkan password. "
                    "Jalankan ulang dengan --password."
                ],
                next=next_steps,
            )

        page_infos: list[PageTextInfo] = []
        raw_texts: list[str] = []
        for index in range(page_count):
            try:
                page = doc[index]
                raw_text: str | None = None
                try:
                    raw_text = page.get_text("text")
                except Exception:  # noqa: BLE001
                    raw_text = ""
                info = analyze_page(page, index + 1, raw_text=raw_text)
            except Exception:  # noqa: BLE001
                raise corrupt_pdf_error(detection) from None
            page_infos.append(info)
            if info.text:
                raw_texts.append(info.text)

        text_layer = overall_text_layer(page_infos)
        pages_without_text = [info.page for info in page_infos if info.text_layer == "none"]
        pages_partial_text = [info.page for info in page_infos if info.text_layer == "partial"]

        try:
            toc = doc.get_toc(simple=True) or []
            has_outline = bool(toc)
            outline_count = len(toc)
        except Exception:  # noqa: BLE001
            has_outline = False
            outline_count = 0

        try:
            info_dict = doc.metadata or {}
        except Exception:  # noqa: BLE001
            info_dict = {}
        metadata_summary = _metadata_summary(info_dict)

        garbled = detect_garbled("\n".join(raw_texts))
        warnings: list[str] = []
        if opened.repaired:
            warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
        if pages_without_text:
            warnings.append(
                f"Halaman {format_page_list(pages_without_text)} tidak memiliki lapisan teks; "
                "gunakan --ocr auto."
            )
        if pages_partial_text:
            warnings.append(
                f"Halaman {format_page_list(pages_partial_text)} hanya memiliki sebagian lapisan "
                "teks; pertimbangkan --ocr auto."
            )
        if garbled.suspected:
            warnings.append(
                "Teks PDF terdeteksi kemungkinan rusak/garbled "
                f"(rasio karakter valid {garbled.valid_ratio:.2f}); pertimbangkan OCR "
                "(--ocr auto)."
            )

        needs_ocr = bool(pages_without_text or pages_partial_text or garbled.suspected)
        recommended = "ocr" if needs_ocr else "read"
        next_steps = _next_commands(path_str, recommended=recommended, has_outline=has_outline)
        fields: dict[str, Any] = {
            "pages": page_count,
            "encrypted": opened.encrypted,
            "locked": False,
            "repaired": opened.repaired,
            "pdf_version": version,
            "text_layer": text_layer,
            "text_layer_pages": [info.to_dict() for info in page_infos],
            "pages_without_text": pages_without_text,
            "pages_partial_text": pages_partial_text,
            "has_outline": has_outline,
            "outline_count": outline_count,
            "garbled": garbled.suspected,
            "metadata": metadata_summary,
            "recommended": recommended,
        }
        return PdfInspection(
            fields=fields,
            warnings=warnings,
            next=next_steps,
            garbled=garbled,
        )
    finally:
        opened.close()
