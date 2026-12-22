"""Single-command DOCX read pipeline: content + metadata + tables + manifest."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..detect import Detection
from ..docx.common import open_docx
from ..docx.images import (
    DocxImageCollector,
    DocxImagesResult,
    apply_ocr_to_images,
    write_docx_images,
)
from ..docx.metadata import extract_docx_metadata
from ..docx.tables import write_docx_tables
from ..docx.text import render_docx
from ..result import CommandOutput, UsageError
from ..util.paths import default_out_dir, ensure_within, safe_join
from ..util.slug import slugify
from ..util.text import truncate_text
from .manifest import build_bundle_manifest, write_json_file


def _add_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def _render_read_markdown(
    *,
    detection: Detection,
    bundle_dir: Path,
    sections: int,
    tables_count: int,
    body: str,
    images_count: int = 0,
) -> str:
    lines = [
        f'doreader read - "{detection.path.name}" (DOCX, {sections} bagian)',
        f"Bundle   : {bundle_dir}",
    ]
    artifacts = ["content.md", "meta.json", "manifest.json"]
    if tables_count:
        artifacts.append(f"tables/ ({tables_count} tabel)")
    if images_count:
        artifacts.append(f"images/ ({images_count} gambar)")
    lines.append(f"Artefak  : {', '.join(artifacts)}")
    return "\n".join(lines) + "\n\n" + body


def run_read_docx_command(
    detection: Detection,
    *,
    out_dir: str | Path | None,
    pages_spec: str | None,
    ocr_mode: str,
    tables_enabled: bool,
    images_enabled: bool,
    max_chars: int,
    password: str | None,
    tracked_changes: str = "final",
    metadata_enabled: bool = True,
    content_enabled: bool = True,
    ocr_images: bool = False,
    lang: str = "id+en",
) -> CommandOutput:
    """Handler for ``doreader read <file>`` (DOCX pipeline)."""

    del ocr_mode, password  # OCR does not apply to DOCX; encrypted Office rejected at detect.
    if max_chars < 1:
        raise UsageError(
            "--max-chars harus berupa bilangan bulat >= 1.",
            hint="Contoh: --max-chars 40000.",
            next=["doreader read --help"],
        )
    if pages_spec:
        raise UsageError(
            "Opsi --pages hanya berlaku untuk PDF; DOCX tidak memiliki nomor halaman tetap.",
            hint="Hapus --pages atau gunakan penanda section.",
            next=["doreader read --help"],
        )
    if tracked_changes not in ("final", "all"):
        raise UsageError(
            "--tracked-changes harus 'final' atau 'all'.",
            next=["doreader read --help"],
        )

    opened = open_docx(detection)
    warnings: list[str] = []
    next_steps: list[str] = []
    image_collector: DocxImageCollector | None = None
    image_result: DocxImagesResult | None = None
    try:
        if images_enabled:
            image_collector = DocxImageCollector(
                opened, tracked_changes=tracked_changes
            )
        rendered = render_docx(
            opened,
            tracked_changes=tracked_changes,
            table_mode="reference" if tables_enabled else "inline",
            image_collector=image_collector,
        )
        if image_collector is not None:
            image_result = DocxImagesResult(
                images=list(image_collector.images),
                occurrences=list(image_collector.occurrences),
                embedded_objects=list(image_collector.embedded_objects),
                warnings=list(image_collector.warnings),
                sections=rendered.sections,
            )
        meta_data = extract_docx_metadata(opened) if metadata_enabled else None
    finally:
        opened.close()

    if not detection.extension_ok:
        _add_unique(
            warnings,
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format}).",
        )
    if image_result is not None:
        for warning in image_result.warnings:
            _add_unique(warnings, warning)

    bundle_dir = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )
    bundle_dir.mkdir(parents=True, exist_ok=True)

    meta_path: Path | None = None
    if metadata_enabled and meta_data is not None:
        meta_path = write_json_file(bundle_dir / "meta.json", meta_data)

    tables_meta: list[dict[str, Any]] = []
    tables_json_path: Path | None = None
    table_csv_paths: list[str] = []
    if tables_enabled:
        written = write_docx_tables(
            bundle_dir / "tables",
            rendered.tables,
            sections=rendered.sections,
        )
        tables_meta = written.metadata
        tables_json_path = written.tables_json
        table_csv_paths = [str(path) for path in written.csv_paths]
        for table in rendered.tables:
            if table.merged_cells:
                _add_unique(
                    warnings,
                    f"Tabel {table.index} berisi {len(table.merged_cells)} sel gabungan "
                    "(gridSpan/vMerge); teks disimpan di sel kiri-atas, sel tercakup "
                    "dikosongkan (lihat merged_cells di tables.json).",
                )
            if table.nested:
                _add_unique(
                    warnings,
                    f"Tabel {table.index} adalah tabel bersarang di dalam sel Tabel "
                    f"{table.parent}; diekstrak sebagai entri terpisah.",
                )

    content_path: Path | None = None
    content_md = ""
    limited_text = ""
    truncated = False
    chars_total = 0
    chars_returned = 0
    if content_enabled:
        content_md = rendered.text
        if not content_md.endswith("\n"):
            content_md += "\n"
        content_path = bundle_dir / "content.md"
        content_path.write_text(content_md, encoding="utf-8", newline="\n")

        chars_total = len(content_md)
        truncated = chars_total > max_chars
        hint = ""
        if truncated:
            hint = (
                f"Naikkan --max-chars atau baca {content_path} untuk konten lengkap."
            )
            _add_unique(
                warnings,
                f"Keluaran terpotong: menampilkan {max_chars} dari {chars_total} karakter. "
                f"Konten lengkap tersedia di {content_path}.",
            )
            _add_unique(
                next_steps,
                f'doreader text "{detection.path}" --max-chars {max_chars * 2}',
            )
        limited = truncate_text(content_md, max_chars, hint=hint)
        limited_text = limited.text
        chars_returned = min(max_chars, chars_total)

    images_entries: list[dict[str, Any]] = []
    image_occurrences: list[dict[str, Any]] = []
    embedded_objects: list[dict[str, Any]] = []
    images_json_path: Path | None = None
    image_paths: list[str] = []
    ocr_info: dict[str, Any] | None = None
    if image_result is not None:
        images_dir = ensure_within(bundle_dir, safe_join(bundle_dir, "images"))
        if ocr_images:
            ocr_info = apply_ocr_to_images(image_result.images, lang=lang, warnings=warnings)
            if not ocr_info.get("available"):
                _add_unique(next_steps, "pip install -r requirements-ocr.txt")
        written_images = write_docx_images(
            images_dir,
            image_result,
            sections=rendered.sections,
            ocr_info=ocr_info,
        )
        images_entries = written_images.entries
        image_occurrences = written_images.occurrence_entries
        embedded_objects = written_images.embedded_objects
        images_json_path = written_images.images_json
        image_paths = [str(path) for path in written_images.image_paths]
        ocr_info = written_images.ocr_info

    manifest_path = bundle_dir / "manifest.json"
    outputs: dict[str, Any] = {
        "bundle": str(bundle_dir),
        "content": str(content_path) if content_path is not None else None,
        "meta": str(meta_path) if meta_path is not None else None,
        "manifest": str(manifest_path),
        "tables_json": str(tables_json_path) if tables_json_path else None,
        "tables": table_csv_paths,
        "images_json": str(images_json_path) if images_json_path else None,
        "images": image_paths,
        "ocr": None,
    }
    header_parts = {
        info.get("part")
        for section in rendered.headers_footers
        for group in ("headers", "footers")
        for info in (section.get(group) or {}).values()
        if info.get("present") and info.get("part")
    }
    header_count = sum(
        1 for part in header_parts if part and "header" in Path(str(part)).name.lower()
    )
    footer_count = sum(
        1 for part in header_parts if part and "footer" in Path(str(part)).name.lower()
    )
    counts = {
        "sections": rendered.sections,
        "tables": len(tables_meta) if tables_enabled else 0,
        "images": len(images_entries) if images_enabled else 0,
        "footnotes": len(rendered.footnotes),
        "endnotes": len(rendered.endnotes),
        "comments": len(rendered.comments),
        "headers": header_count,
        "footers": footer_count,
    }
    extra: dict[str, Any] = {
        "tracked_changes": tracked_changes,
        "headers_footers": rendered.headers_footers,
        "comments": rendered.comments,
        "footnotes": rendered.footnotes,
        "endnotes": rendered.endnotes,
    }
    if images_enabled:
        extra["images"] = images_entries
        extra["image_occurrences"] = image_occurrences
        extra["embedded_objects"] = embedded_objects
        if ocr_info is not None:
            extra["ocr_images"] = ocr_info
    manifest = build_bundle_manifest(
        detection=detection,
        bundle_dir=bundle_dir,
        outputs=outputs,
        counts=counts,
        warnings=warnings,
        next_steps=next_steps,
        extra=extra,
    )
    write_json_file(manifest_path, manifest)

    data: dict[str, Any] = {
        "format": "docx",
        "bundle_dir": str(bundle_dir),
        "out_dir": str(bundle_dir),
        "tracked_changes": tracked_changes,
        "sections": rendered.sections,
        "tables_requested": tables_enabled,
        "images_requested": images_enabled,
        "metadata_requested": metadata_enabled,
        "content_requested": content_enabled,
        "truncated": truncated,
        "chars_total": chars_total,
        "chars_returned": chars_returned,
        "text": limited_text,
        "outputs": outputs,
        "counts": counts,
        "tables": tables_meta,
        "images": images_entries,
        "image_occurrences": image_occurrences,
        "embedded_objects": embedded_objects,
        "headers_footers": rendered.headers_footers,
        "comments": rendered.comments,
        "footnotes": rendered.footnotes,
        "endnotes": rendered.endnotes,
    }
    if ocr_info is not None:
        data["ocr_images"] = ocr_info
    markdown = _render_read_markdown(
        detection=detection,
        bundle_dir=bundle_dir,
        sections=rendered.sections,
        tables_count=len(tables_meta) if tables_enabled else 0,
        body=limited_text,
        images_count=len(images_entries) if images_enabled else 0,
    ).rstrip("\n")
    if warnings:
        markdown += "\n\nPeringatan:\n" + "\n".join(f"- {warning}" for warning in warnings)
    if next_steps:
        markdown += "\n\nLangkah berikutnya:\n" + "\n".join(f"- {step}" for step in next_steps)
    markdown += "\n"

    return CommandOutput(
        data=data,
        markdown=markdown,
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )
