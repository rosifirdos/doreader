"""Single-command PDF read pipeline: text + OCR + metadata + tables + images → bundle."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..ocr import DEFAULT_OCR_DPI, OCR_INSTALL_COMMAND, parse_language_spec, select_backend
from ..pdf.images import (
    extract_pdf_images,
    write_pdf_images,
)
from ..pdf.metadata import extract_metadata
from ..pdf.ocr import (
    OCR_JSON_FILENAME,
    OcrPageResult,
    build_ocr_payload,
    make_text_layer_result,
    run_ocr_pages,
    source_marker,
)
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


def _split_page_bodies(text: str) -> dict[int, str]:
    """Return rendered text body per page (without page/source markers)."""

    bodies: dict[int, str] = {}
    for match in _PAGE_BLOCK_RE.finditer(text):
        bodies[int(match.group(2))] = match.group(3).strip("\n")
    return bodies


def _merge_page_sources(text: str, entries: dict[int, OcrPageResult]) -> str:
    """Rewrite page blocks with source markers and OCR text where available."""

    def repl(match: re.Match[str]) -> str:
        number = int(match.group(2))
        body = match.group(3).strip("\n")
        entry = entries.get(number)
        if entry is None:
            return match.group(0)
        if entry.source == "ocr" and entry.text.strip():
            body = entry.text.strip("\n")
        lines = [f"<!-- page: {number} -->", source_marker(entry)]
        if body:
            lines.append(body)
        lines.append("<!-- /page -->")
        return "\n".join(lines)

    return _PAGE_BLOCK_RE.sub(repl, text)


def _render_read_markdown(
    *,
    detection: Detection,
    pages_total: int,
    bundle_dir: Path,
    tables_count: int,
    images_count: int,
    body: str,
    ocr_json_path: Path | None = None,
    ocr_pages_count: int = 0,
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
    if ocr_json_path is not None:
        artifacts.append(f"ocr.json ({ocr_pages_count} halaman OCR)")
    lines.append(f"Artefak  : {', '.join(artifacts)}")
    return "\n".join(lines) + "\n\n" + body


def run_read_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    out_dir: str | Path | None,
    ocr_mode: str,
    lang: str,
    tables_enabled: bool,
    images_enabled: bool,
    max_chars: int,
    password: str | None,
    metadata_enabled: bool = True,
    content_enabled: bool = True,
) -> CommandOutput:
    """Handler for ``doreader read <file>`` (PDF pipeline for E3/E4).

    ``metadata_enabled``/``content_enabled`` let the batch pipeline (E7) request
    only the artifacts selected through ``--tasks`` while reusing this same code.
    """

    if max_chars < 1:
        raise UsageError(
            "--max-chars harus berupa bilangan bulat >= 1.",
            hint="Contoh: --max-chars 40000.",
            next=["doreader read --help"],
        )
    normalized_lang = "+".join(parse_language_spec(lang))

    extraction = extract_pdf_text(
        detection,
        pages_spec=pages_spec,
        mode="layout",
        password=password,
        command="read",
    )
    selected = list(extraction.pages)
    pages_total = extraction.pages_total
    page_infos = {info.page: info for info in extraction.page_infos}
    page_bodies = _split_page_bodies(extraction.text)

    bundle_dir = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )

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

    # ------------------------------------------------------------------
    # OCR (E4): auto = halaman partial/none, force = semua halaman, never = tidak sama sekali
    # ------------------------------------------------------------------
    ocr_entries: dict[int, OcrPageResult] = {}
    ordered_ocr_entries: list[OcrPageResult] = []
    ocr_backend_name: str | None = None
    ocr_json_path: Path | None = None
    ocr_meta: dict[str, Any] | None = None
    backend_missing = False
    pages_needing_ocr: list[int] = []
    if ocr_mode == "auto":
        pages_needing_ocr = [
            page
            for page in selected
            if page_infos.get(page) is not None
            and page_infos[page].text_layer in ("none", "partial")
        ]
    elif ocr_mode == "force":
        pages_needing_ocr = list(selected)

    if pages_needing_ocr:
        backend = select_backend()
        if backend is None:
            backend_missing = True
            pages_label = format_page_list(pages_needing_ocr)
            _add_unique(
                warnings,
                f"Halaman {pages_label} memerlukan OCR (mode --ocr {ocr_mode}), tetapi backend "
                f"OCR tidak tersedia. Pasang dengan '{OCR_INSTALL_COMMAND}', lalu jalankan ulang; "
                "atau gunakan 'doreader pages' untuk pemeriksaan visual.",
            )
            _add_unique(next_steps, OCR_INSTALL_COMMAND)
            page_spec = format_page_spec(pages_needing_ocr)
            _add_unique(
                next_steps,
                f'doreader pages "{detection.path}" --pages {page_spec} --dpi 150 '
                f'--out "{bundle_dir / "pages"}"',
            )
        else:
            ocr_run = run_ocr_pages(
                detection,
                pages=pages_needing_ocr,
                lang=normalized_lang,
                out_dir=bundle_dir,
                password=password,
                force=ocr_mode == "force",
                dpi=DEFAULT_OCR_DPI,
                command="read",
                backend=backend,
            )
            ocr_backend_name = ocr_run.backend
            for warning in ocr_run.warnings:
                _add_unique(warnings, warning)
            for entry in ocr_run.results:
                ocr_entries[entry.page] = entry
            for page in selected:
                if page not in ocr_entries:
                    ocr_entries[page] = make_text_layer_result(page, page_bodies.get(page, ""))
                ordered_ocr_entries.append(ocr_entries[page])
            ocr_json_path = bundle_dir / OCR_JSON_FILENAME
            ocr_meta = {
                "backend": ocr_run.backend,
                "languages": ocr_run.languages,
                "lang": ocr_run.lang,
                "dpi": ocr_run.dpi,
            }

    unresolved_empty = [page for page in extraction.empty_pages if page not in ocr_entries]
    if unresolved_empty:
        pages_label = format_page_list(unresolved_empty)
        if ocr_mode == "never":
            _add_unique(
                warnings,
                f"Halaman {pages_label} tidak memiliki lapisan teks; --ocr never aktif sehingga "
                "tidak ada OCR yang dijalankan. Gunakan 'doreader pages' untuk pemeriksaan visual.",
            )
        elif not backend_missing:
            _add_unique(
                warnings,
                f"Halaman {pages_label} tidak memiliki lapisan teks; gunakan 'doreader pages' "
                "untuk fallback visual.",
            )

    partial_pages = [
        info.page for info in extraction.page_infos if info.text_layer == "partial"
    ]
    if ocr_mode == "never" and partial_pages:
        _add_unique(
            warnings,
            f"Halaman {format_page_list(partial_pages)} hanya memiliki sebagian lapisan teks; "
            "--ocr never aktif sehingga tidak ada OCR yang dijalankan.",
        )

    ocr_covered_all = bool(ordered_ocr_entries) and all(
        entry.source == "ocr" for entry in ordered_ocr_entries
    )
    if extraction.garbled_suspected and not ocr_covered_all:
        pages = extraction.garbled_pages or selected
        _add_unique(
            warnings,
            f"Teks pada halaman {format_page_list(pages)} terdeteksi kemungkinan rusak/garbled "
            f"(rasio karakter valid {extraction.garbled.valid_ratio:.2f}); pertimbangkan OCR "
            "(--ocr force).",
        )

    bundle_dir.mkdir(parents=True, exist_ok=True)

    meta_path: Path | None = None
    if metadata_enabled:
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

    content_path: Path | None = None
    content_md = ""
    limited_text = ""
    truncated = False
    chars_total = 0
    chars_returned = 0
    if content_enabled:
        base_content = extraction.text
        if ocr_entries:
            base_content = _merge_page_sources(base_content, ocr_entries)
        content_md = _inject_page_references(
            base_content,
            tables=tables_meta,
            images=images_meta,
        )
        if not content_md.endswith("\n"):
            content_md += "\n"
        content_path = bundle_dir / "content.md"
        content_path.write_text(content_md, encoding="utf-8", newline="\n")

        chars_total = len(content_md)
        truncated = chars_total > max_chars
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
                    f"Keluaran terpotong: menampilkan {max_chars} dari {chars_total} karakter. "
                    f"Konten lengkap tersedia di {content_path}.",
                )
                for step in continuation:
                    _add_unique(next_steps, step)
        limited = truncate_text(content_md, max_chars, hint=hint)
        limited_text = limited.text
        chars_returned = min(max_chars, chars_total)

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
        "ocr": str(ocr_json_path) if ocr_json_path else None,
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

    if ocr_json_path is not None and ocr_meta is not None:
        ocr_payload = build_ocr_payload(
            command="read",
            detection=detection,
            backend=ocr_meta["backend"],
            languages=ocr_meta["languages"],
            lang=ocr_meta["lang"],
            dpi=ocr_meta["dpi"],
            pages_total=pages_total,
            pages_selected=selected,
            entries=ordered_ocr_entries,
            warnings=warnings,
            ocr_mode=ocr_mode,
        )
        write_json_file(ocr_json_path, ocr_payload)

    ocr_page_numbers = [
        entry.page for entry in ordered_ocr_entries if entry.source == "ocr"
    ]
    data: dict[str, Any] = {
        "format": "pdf",
        "bundle_dir": str(bundle_dir),
        "out_dir": str(bundle_dir),
        "pages_total": pages_total,
        "pages": selected,
        "ocr_mode": ocr_mode,
        "ocr_lang": normalized_lang,
        "ocr_backend": ocr_backend_name,
        "ocr_pages": ocr_page_numbers,
        "ocr_json": str(ocr_json_path) if ocr_json_path else None,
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
        "images": images_meta,
    }
    markdown = _render_read_markdown(
        detection=detection,
        pages_total=pages_total,
        bundle_dir=bundle_dir,
        tables_count=len(tables_meta),
        images_count=len(images_meta),
        body=limited_text,
        ocr_json_path=ocr_json_path,
        ocr_pages_count=len(ocr_page_numbers),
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
