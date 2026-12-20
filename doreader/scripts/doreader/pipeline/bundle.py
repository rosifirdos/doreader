"""Single-command PDF read pipeline: text + metadata + tables + images → bundle."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..pdf.images import (
    extract_pdf_images,
    write_pdf_images,
)
from ..pdf.metadata import extract_metadata
from ..pdf.tables import (
    extract_pdf_tables,
    write_tables,
)
from ..pdf.text import extract_pdf_text, truncation_plan
from ..result import CommandOutput, UsageError
from ..util.pages import format_page_list, format_page_spec
from ..util.paths import default_out_dir
from ..util.slug import slugify
from ..util.text import truncate_text
from .manifest import build_bundle_manifest, write_json_file

_PAGE_BLOCK_RE = re.compile(
    r"(<!-- page: (\d+) -->)(.*?)(<!-- /page -->)",
    re.DOTALL,
)


def _add_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def _inject_page_references(
    text: str,
    *,
    tables: list[dict[str, Any]],
    images: list[dict[str, Any]],
) -> str:
    """Insert table/image reference markers inside each ``<!-- page: N -->`` block."""

    tables_by_page: dict[int, list[str]] = {}
    for entry in tables:
        page = int(entry["page"])
        page_ref = f"tables/{entry['file']}"
        tables_by_page.setdefault(page, []).append(f"[Tabel {entry['index']} → {page_ref}]")

    images_by_page: dict[int, list[str]] = {}
    for entry in images:
        pages = entry.get("pages") or []
        if not pages:
            continue
        first_page = int(pages[0])
        images_by_page.setdefault(first_page, []).append(
            f"![Gambar {entry['index']}: hal. {first_page}](images/{entry['file']})"
        )

    def repl(match: re.Match[str]) -> str:
        number = int(match.group(2))
        body = match.group(3).strip("\n")
        refs = [*tables_by_page.get(number, []), *images_by_page.get(number, [])]
        if refs:
            ref_block = "\n".join(refs)
            inner = f"{body}\n\n{ref_block}" if body else ref_block
            return f"<!-- page: {number} -->\n{inner}\n<!-- /page -->"
        if body:
            return f"<!-- page: {number} -->\n{body}\n<!-- /page -->"
        return f"<!-- page: {number} -->\n<!-- /page -->"

    return _PAGE_BLOCK_RE.sub(repl, text)


def _render_read_markdown(
    *,
    detection: Detection,
    pages_total: int,
    bundle_dir: Path,
    tables_count: int,
    images_count: int,
    body: str,
) -> str:
    lines = [
        f'doreader read - "{detection.path.name}" (PDF, {pages_total} halaman)',
        f"Bundle   : {bundle_dir}",
    ]
    artifacts = ["content.md", "meta.json", "manifest.json"]
    if tables_count:
        artifacts.append(f"tables/ ({tables_count} tabel)")
    if images_count:
        artifacts.append(f"images/ ({images_count} gambar)")
    lines.append(f"Artefak  : {', '.join(artifacts)}")
    return "\n".join(lines) + "\n\n" + body


def run_read_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    out_dir: str | None,
    ocr_mode: str,
    lang: str,
    tables_enabled: bool,
    images_enabled: bool,
    max_chars: int,
    password: str | None,
) -> CommandOutput:
    """Handler for ``doreader read <file>`` (PDF pipeline for E3)."""

    if max_chars < 1:
        raise UsageError(
            "--max-chars harus berupa bilangan bulat >= 1.",
            hint="Contoh: --max-chars 40000.",
            next=["doreader read --help"],
        )

    extraction = extract_pdf_text(
        detection,
        pages_spec=pages_spec,
        mode="layout",
        password=password,
        command="read",
    )
    selected = list(extraction.pages)
    pages_total = extraction.pages_total

    warnings: list[str] = []
    next_steps: list[str] = []

    if not detection.extension_ok:
        _add_unique(
            warnings,
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format}).",
        )
    if extraction.repaired:
        _add_unique(warnings, "PDF rusak ringan terdeteksi dan dipulihkan otomatis.")

    # OCR is implemented in E4; until then read extracts available text layers and warns.
    if ocr_mode == "force":
        _add_unique(
            warnings,
            "Mode --ocr force belum diimplementasikan pada milestone ini (epic E4); "
            "teks diambil dari lapisan teks yang tersedia.",
        )
    if extraction.empty_pages:
        pages_label = format_page_list(extraction.empty_pages)
        if ocr_mode == "never":
            _add_unique(
                warnings,
                f"Halaman {pages_label} tidak memiliki lapisan teks; --ocr never aktif sehingga "
                "tidak ada OCR yang dijalankan. Gunakan 'doreader pages' untuk pemeriksaan visual.",
            )
        else:
            _add_unique(
                warnings,
                f"Halaman {pages_label} tidak memiliki lapisan teks; OCR otomatis belum tersedia "
                "pada milestone ini (epic E4). Gunakan 'doreader pages' untuk fallback visual.",
            )
    if extraction.garbled_suspected:
        pages = extraction.garbled_pages or selected
        _add_unique(
            warnings,
            f"Teks pada halaman {format_page_list(pages)} terdeteksi kemungkinan rusak/garbled "
            f"(rasio karakter valid {extraction.garbled.valid_ratio:.2f}); pertimbangkan OCR.",
        )

    bundle_dir = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )
    bundle_dir.mkdir(parents=True, exist_ok=True)

    meta_result = extract_metadata(detection, password=password)
    for warning in meta_result.warnings:
        _add_unique(warnings, warning)
    meta_path = write_json_file(bundle_dir / "meta.json", meta_result.data)

    tables_meta: list[dict[str, Any]] = []
    tables_json_path: Path | None = None
    table_csv_paths: list[str] = []
    if tables_enabled:
        table_result = extract_pdf_tables(
            detection,
            pages_spec=pages_spec,
            password=password,
        )
        for warning in table_result.warnings:
            _add_unique(warnings, warning)
        written_tables = write_tables(
            bundle_dir / "tables",
            table_result.tables,
            pages=table_result.pages,
            page_count=table_result.pages_total,
        )
        tables_meta = written_tables.metadata
        tables_json_path = written_tables.tables_json
        table_csv_paths = [str(path) for path in written_tables.csv_paths]
        if not table_result.tables:
            page_spec = format_page_spec(selected)
            pages_cmd = (
                f'doreader pages "{detection.path}" --pages {page_spec} --dpi 150 '
                f'--out "{bundle_dir / "pages"}"'
            )
            _add_unique(
                warnings,
                "Tidak ada tabel yang terdeteksi pada halaman yang dipilih; gunakan "
                f"'doreader pages' untuk pemeriksaan visual: {pages_cmd}",
            )
            _add_unique(next_steps, pages_cmd)

    images_meta: list[dict[str, Any]] = []
    images_json_path: Path | None = None
    image_paths: list[str] = []
    if images_enabled:
        image_result = extract_pdf_images(
            detection,
            pages_spec=pages_spec,
            password=password,
        )
        for warning in image_result.warnings:
            _add_unique(warnings, warning)
        written_images = write_pdf_images(
            bundle_dir / "images",
            image_result.images,
            pages=image_result.pages,
            page_count=image_result.pages_total,
        )
        images_meta = written_images.entries
        images_json_path = written_images.images_json
        image_paths = [str(path) for path in written_images.image_paths]

    content_md = _inject_page_references(
        extraction.text,
        tables=tables_meta,
        images=images_meta,
    )
    if not content_md.endswith("\n"):
        content_md += "\n"
    content_path = bundle_dir / "content.md"
    content_path.write_text(content_md, encoding="utf-8", newline="\n")

    truncated = len(content_md) > max_chars
    hint = ""
    if truncated:
        hint, continuation = truncation_plan(
            content_md,
            max_chars=max_chars,
            path=str(detection.path),
            selected_pages=selected,
        )
        if continuation:
            _add_unique(
                warnings,
                f"Keluaran terpotong: menampilkan {max_chars} dari {len(content_md)} karakter. "
                f"Konten lengkap tersedia di {content_path}.",
            )
            for step in continuation:
                _add_unique(next_steps, step)
    limited = truncate_text(content_md, max_chars, hint=hint)

    manifest_path = bundle_dir / "manifest.json"
    outputs: dict[str, Any] = {
        "bundle": str(bundle_dir),
        "content": str(content_path),
        "meta": str(meta_path),
        "manifest": str(manifest_path),
        "tables_json": str(tables_json_path) if tables_json_path else None,
        "tables": table_csv_paths,
        "images_json": str(images_json_path) if images_json_path else None,
        "images": image_paths,
        "ocr": None,
    }
    counts = {
        "pages": len(selected),
        "tables": len(tables_meta),
        "images": len(images_meta),
    }
    manifest = build_bundle_manifest(
        detection=detection,
        bundle_dir=bundle_dir,
        outputs=outputs,
        counts=counts,
        warnings=warnings,
        next_steps=next_steps,
    )
    write_json_file(manifest_path, manifest)

    data: dict[str, Any] = {
        "format": "pdf",
        "bundle_dir": str(bundle_dir),
        "out_dir": str(bundle_dir),
        "pages_total": pages_total,
        "pages": selected,
        "ocr_mode": ocr_mode,
        "ocr_lang": lang,
        "tables_requested": tables_enabled,
        "images_requested": images_enabled,
        "truncated": truncated,
        "chars_total": len(content_md),
        "chars_returned": min(max_chars, len(content_md)),
        "text": limited.text,
        "outputs": outputs,
        "counts": counts,
        "tables": tables_meta,
        "images": images_meta,
    }
    markdown = _render_read_markdown(
        detection=detection,
        pages_total=pages_total,
        bundle_dir=bundle_dir,
        tables_count=len(tables_meta),
        images_count=len(images_meta),
        body=limited.text,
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
