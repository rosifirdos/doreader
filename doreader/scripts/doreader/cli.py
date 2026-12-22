"""Command-line interface for doreader.

stdout always carries the command result (Markdown or JSON envelope);
diagnostic logs go to stderr. Exit codes follow the output contract.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Callable, Sequence
from typing import Any

from . import __version__
from .detect import (
    FORMAT_LABELS,
    detect_file,
    unsupported_error,
)
from .result import (
    COMMAND_NAMES,
    CapabilityUnavailableError,
    CommandOutput,
    DoreaderError,
    ExitCode,
    UsageError,
    make_envelope,
    render_error_markdown,
    render_json,
)
from .util.pages import format_page_list
from .util.paths import resolve_input
from .util.text import DEFAULT_MAX_CHARS

logger = logging.getLogger("doreader")


class DoreaderArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises a structured UsageError instead of exiting."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise UsageError(
            f"Argumen CLI tidak valid: {message}",
            hint="Jalankan 'doreader --help' atau 'doreader <command> --help'.",
            next=["doreader --help", "doreader doctor"],
        )


def _add_format_option(
    parser: argparse.ArgumentParser,
    *,
    choices: tuple[str, ...] = ("md", "json"),
) -> None:
    parser.add_argument(
        "--format",
        choices=choices,
        default="md",
        help="Format keluaran: md (default) atau json.",
    )


def _add_file_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", metavar="FILE", help="Path file PDF atau DOCX.")


def build_parser() -> DoreaderArgumentParser:
    """Build the root parser with all subcommands registered."""

    parser = DoreaderArgumentParser(
        prog="doreader",
        description=(
            "Agent Skill + CLI untuk membaca PDF dan DOCX. "
            "Semua perintah mencetak hasil ke stdout dan log ke stderr."
        ),
        epilog="Dokumentasi lengkap: references/commands.md di folder skill.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        metavar="<command>",
        parser_class=DoreaderArgumentParser,
    )

    # doctor ---------------------------------------------------------------
    p_doctor = subparsers.add_parser(
        "doctor",
        help="Cek lingkungan: Python, pustaka, backend OCR, format didukung.",
        description="Memeriksa lingkungan dan melaporkan kapabilitas yang tersedia.",
    )
    _add_format_option(p_doctor)

    # inspect --------------------------------------------------------------
    p_inspect = subparsers.add_parser(
        "inspect",
        help="Deteksi format nyata, struktur dokumen, text layer, dan rekomendasi.",
        description=(
            "Mendeteksi format file dari isi (bukan ekstensi). Untuk PDF: jumlah halaman, "
            "status enkripsi, text layer per halaman, outline, ringkasan metadata, dan "
            "rekomendasi perintah berikutnya."
        ),
    )
    p_inspect.add_argument("paths", nargs="+", metavar="PATH", help="Satu atau lebih file.")
    p_inspect.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk PDF terenkripsi."
    )
    _add_format_option(p_inspect)

    # read -----------------------------------------------------------------
    p_read = subparsers.add_parser(
        "read",
        help="Pipeline satu perintah: teks/OCR, metadata, tabel, dan bundle output.",
        description="Membaca dokumen dan menulis bundle (content.md, meta.json, tables/, ...).",
    )
    _add_file_argument(p_read)
    p_read.add_argument("--out", metavar="DIR", help="Folder output untuk bundle.")
    p_read.add_argument("--pages", metavar="RANGE", help="Rentang halaman, mis. 1,3-5,9.")
    p_read.add_argument(
        "--ocr",
        choices=("auto", "force", "never"),
        default="auto",
        help="Mode OCR untuk halaman scan (default: auto).",
    )
    p_read.add_argument(
        "--lang", default="id+en", metavar="LANGS", help="Bahasa OCR (default: id+en)."
    )
    p_read.add_argument(
        "--tables",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Ekstrak tabel (default: aktif).",
    )
    p_read.add_argument("--images", action="store_true", help="Ekstrak gambar ke images/.")
    p_read.add_argument(
        "--max-chars",
        type=int,
        default=DEFAULT_MAX_CHARS,
        metavar="N",
        help=f"Batas karakter isi yang dicetak (default: {DEFAULT_MAX_CHARS}).",
    )
    p_read.add_argument(
        "--tracked-changes",
        choices=("final", "all"),
        default="final",
        help="Tampilan tracked changes DOCX: final (default) atau all.",
    )
    p_read.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk dokumen terenkripsi."
    )
    _add_format_option(p_read)

    # text -----------------------------------------------------------------
    p_text = subparsers.add_parser(
        "text",
        help="Ekstrak teks dengan penanda halaman/section.",
        description="Mengekstrak teks berurutan dengan penanda halaman (PDF) atau section (DOCX).",
    )
    _add_file_argument(p_text)
    p_text.add_argument("--pages", metavar="RANGE", help="Rentang halaman, mis. 1,3-5,9.")
    p_text.add_argument(
        "--mode",
        choices=("plain", "blocks", "layout"),
        default="layout",
        help="Mode ekstraksi teks (default: layout).",
    )
    p_text.add_argument(
        "--max-chars",
        type=int,
        default=DEFAULT_MAX_CHARS,
        metavar="N",
        help=f"Batas karakter keluaran (default: {DEFAULT_MAX_CHARS}).",
    )
    p_text.add_argument(
        "--tracked-changes",
        choices=("final", "all"),
        default="final",
        help="Tampilan tracked changes DOCX: final (default) atau all.",
    )
    p_text.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk dokumen terenkripsi."
    )
    _add_format_option(p_text)

    # tables ---------------------------------------------------------------
    p_tables = subparsers.add_parser(
        "tables",
        help="Ekstrak tabel ke CSV/JSON/Markdown.",
        description="Mengekstrak tabel dari PDF atau DOCX beserta anchor lokasinya.",
    )
    _add_file_argument(p_tables)
    p_tables.add_argument("--pages", metavar="RANGE", help="Rentang halaman, mis. 1,3-5,9.")
    p_tables.add_argument("--out", metavar="DIR", help="Folder output untuk CSV/JSON.")
    p_tables.add_argument(
        "--tracked-changes",
        choices=("final", "all"),
        default="final",
        help="Tampilan tracked changes DOCX: final (default) atau all.",
    )
    p_tables.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk PDF terenkripsi."
    )
    _add_format_option(p_tables, choices=("md", "json", "csv"))

    # metadata -------------------------------------------------------------
    p_metadata = subparsers.add_parser(
        "metadata",
        help="Tampilkan metadata dokumen.",
        description="Menampilkan metadata PDF atau DOCX dalam format md/json.",
    )
    _add_file_argument(p_metadata)
    p_metadata.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk PDF terenkripsi."
    )
    _add_format_option(p_metadata)

    # outline --------------------------------------------------------------
    p_outline = subparsers.add_parser(
        "outline",
        help="Daftar isi PDF (bookmark) atau struktur heading DOCX.",
        description="Menampilkan daftar isi PDF atau struktur heading DOCX.",
    )
    _add_file_argument(p_outline)
    p_outline.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk PDF terenkripsi."
    )
    _add_format_option(p_outline)

    # images ---------------------------------------------------------------
    p_images = subparsers.add_parser(
        "images",
        help="Ekstrak gambar + manifest anchor.",
        description="Mengekstrak gambar tertanam ke images/ beserta manifest dan anchornya.",
    )
    _add_file_argument(p_images)
    p_images.add_argument("--pages", metavar="RANGE", help="Rentang halaman, mis. 1,3-5,9.")
    p_images.add_argument("--out", metavar="DIR", help="Folder output untuk gambar.")
    p_images.add_argument(
        "--ocr-images", action="store_true", help="Jalankan OCR pada gambar berisi teks."
    )
    p_images.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk PDF terenkripsi."
    )
    p_images.add_argument(
        "--lang", default="id+en", metavar="LANGS", help="Bahasa OCR (default: id+en)."
    )
    _add_format_option(p_images)

    # pages ----------------------------------------------------------------
    p_pages = subparsers.add_parser(
        "pages",
        help="Render halaman terpilih ke PNG (untuk dibaca visual oleh agent).",
        description="Merender halaman PDF terpilih menjadi gambar PNG.",
    )
    _add_file_argument(p_pages)
    p_pages.add_argument("--pages", metavar="RANGE", help="Rentang halaman, mis. 3,5-7.")
    p_pages.add_argument(
        "--dpi", type=int, default=150, metavar="N", help="Resolusi render (default: 150)."
    )
    p_pages.add_argument("--out", metavar="DIR", help="Folder output untuk PNG.")
    p_pages.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk PDF terenkripsi."
    )
    _add_format_option(p_pages)

    # ocr ------------------------------------------------------------------
    p_ocr = subparsers.add_parser(
        "ocr",
        help="OCR halaman scan.",
        description="Menjalankan OCR lokal pada halaman terpilih dan menulis ocr.json.",
    )
    _add_file_argument(p_ocr)
    p_ocr.add_argument("--pages", metavar="RANGE", help="Rentang halaman, mis. 1,3-5,9.")
    p_ocr.add_argument(
        "--lang", default="id+en", metavar="LANGS", help="Bahasa OCR (default: id+en)."
    )
    p_ocr.add_argument("--out", metavar="DIR", help="Folder output untuk hasil OCR.")
    p_ocr.add_argument("--force", action="store_true", help="Paksa OCR ulang meski cache tersedia.")
    p_ocr.add_argument(
        "--dpi",
        type=int,
        default=300,
        metavar="N",
        help="Resolusi render halaman sebelum OCR (default: 300).",
    )
    p_ocr.add_argument(
        "--password", metavar="PASSWORD", help="Password untuk PDF terenkripsi."
    )
    _add_format_option(p_ocr)

    # batch ----------------------------------------------------------------
    p_batch = subparsers.add_parser(
        "batch",
        help="Proses banyak file/folder/glob menjadi bundle + manifest.",
        description="Memproses banyak dokumen sekaligus dengan manifest terstruktur dan resume.",
    )
    p_batch.add_argument("inputs", nargs="+", metavar="INPUT", help="File, folder, atau pola glob.")
    p_batch.add_argument("--out", metavar="DIR", help="Folder output untuk semua bundle.")
    p_batch.add_argument(
        "--tasks",
        default="text,tables,metadata",
        metavar="LIST",
        help="Daftar tugas dipisah koma (default: text,tables,metadata).",
    )
    p_batch.add_argument(
        "--jobs", type=int, default=1, metavar="N", help="Jumlah pekerja paralel (default: 1)."
    )
    p_batch.add_argument("--resume", action="store_true", help="Lewati file yang sudah selesai.")
    p_batch.add_argument(
        "--recursive", action="store_true", help="Telusuri folder secara rekursif."
    )
    p_batch.add_argument(
        "--continue-on-error",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Lanjutkan meski ada file gagal (default: aktif).",
    )
    p_batch.add_argument(
        "--fail-fast", action="store_true", help="Hentikan batch pada file gagal pertama."
    )
    _add_format_option(p_batch)

    return parser


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def _cmd_doctor(args: argparse.Namespace) -> CommandOutput:
    from .doctor import collect_doctor

    return collect_doctor()


def _render_inspect_markdown(
    items: list[dict[str, Any]],
    warnings: list[str],
    summary: dict[str, Any] | None = None,
) -> str:
    lines: list[str] = []
    if summary is not None:
        lines.append(
            "doreader inspect - "
            f"{summary['total']} path, {summary['supported']} didukung, {summary['failed']} gagal"
        )
    else:
        lines.append("doreader inspect")
    for item in items:
        if "format" not in item:
            message = item.get("error", {}).get("message", "gagal")
            lines.append(f"- {item.get('path', '?')}: GAGAL - {message}")
            continue
        fmt = item.get("format", "?")
        label = FORMAT_LABELS.get(fmt, fmt)
        supported = "didukung" if item.get("supported") else "tidak didukung"
        ext_state = "sesuai" if item.get("extension_ok", True) else "TIDAK sesuai"
        lines.append(f"- {item.get('path', '?')}")
        lines.append(f"  Format   : {label} ({fmt}) - {supported}")
        lines.append(f"  Ukuran   : {item.get('size_bytes', 0)} byte")
        lines.append(f"  SHA-256  : {item.get('sha256', '-')}")
        lines.append(f"  Ekstensi : {item.get('extension') or '(tanpa ekstensi)'} ({ext_state})")
        if fmt == "pdf" and "pages" in item:
            lines.extend(_render_pdf_inspect_lines(item))
        if fmt == "docx" and "sections" in item:
            lines.extend(_render_docx_inspect_lines(item))
        if "error" in item:
            lines.append(f"  Status   : GAGAL - {item['error'].get('message', '')}")
    if warnings:
        lines.append("Peringatan:")
        lines.extend(f"  - {warning}" for warning in warnings)
    return "\n".join(lines) + "\n"


def _render_pdf_inspect_lines(item: dict[str, Any]) -> list[str]:
    lines = [f"  Halaman  : {item.get('pages')}"]
    if item.get("pdf_version"):
        lines.append(f"  Versi PDF: {item['pdf_version']}")
    encrypted = item.get("encrypted")
    lock_note = " (terkunci, butuh --password)" if item.get("locked") else ""
    lines.append(f"  Enkripsi : {'ya' + lock_note if encrypted else 'tidak'}")
    if item.get("repaired"):
        lines.append("  Perbaikan: PDF rusak ringan dipulihkan otomatis")
    if item.get("text_layer") is not None:
        lines.append(f"  Text layer: {item['text_layer']}")
    if item.get("pages_without_text"):
        lines.append(f"  Tanpa teks: {format_page_list(item['pages_without_text'])}")
    if item.get("pages_partial_text"):
        lines.append(f"  Teks sebagian: {format_page_list(item['pages_partial_text'])}")
    has_outline = item.get("has_outline")
    if has_outline is not None:
        if has_outline:
            lines.append(f"  Outline  : ada ({item.get('outline_count', 0)} bookmark)")
        else:
            lines.append("  Outline  : tidak ada")
    metadata = item.get("metadata") or {}
    if metadata.get("title"):
        lines.append(f"  Judul    : {metadata['title']}")
    if metadata.get("author"):
        lines.append(f"  Penulis  : {metadata['author']}")
    if item.get("garbled"):
        lines.append("  Garbled  : terdeteksi kemungkinan teks rusak")
    if item.get("recommended"):
        lines.append(f"  Rekomendasi: {item['recommended']}")
    return lines


def _render_docx_inspect_lines(item: dict[str, Any]) -> list[str]:
    lines = [
        f"  Section  : {item.get('sections', 0)}",
        f"  Paragraf : {item.get('paragraphs', 0)}",
        f"  Tabel    : {item.get('tables', 0)}",
        f"  Gambar   : {item.get('images', 0)}",
        f"  Header   : {item.get('headers', 0)}",
        f"  Footer   : {item.get('footers', 0)}",
        f"  Footnote : {item.get('footnotes', 0)}",
        f"  Endnote  : {item.get('endnotes', 0)}",
        f"  Komentar : {item.get('comments', 0)}",
    ]
    metadata = item.get("metadata") or {}
    if metadata.get("title"):
        lines.append(f"  Judul    : {metadata['title']}")
    if metadata.get("creator"):
        lines.append(f"  Pembuat  : {metadata['creator']}")
    if metadata.get("company"):
        lines.append(f"  Perusahaan: {metadata['company']}")
    if item.get("recommended"):
        lines.append(f"  Rekomendasi: {item['recommended']}")
    return lines


def _inspect_single(raw: str, password: str | None = None) -> CommandOutput:
    detection = detect_file(raw)
    if not detection.supported:
        raise unsupported_error(detection)
    item = detection.to_dict()
    warnings: list[str] = []
    next_steps: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    if detection.format == "pdf":
        from .pdf.inspect import inspect_pdf

        inspection = inspect_pdf(detection, password=password)
        item.update(inspection.fields)
        warnings.extend(inspection.warnings)
        next_steps = list(inspection.next)
    elif detection.format == "docx":
        from .docx.inspect import inspect_docx

        inspection = inspect_docx(detection)
        item.update(inspection.fields)
        warnings.extend(inspection.warnings)
        next_steps = list(inspection.next)
    markdown = _render_inspect_markdown([item], warnings)
    return CommandOutput(
        data=item,
        markdown=markdown,
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )


def _inspect_many(raw_paths: list[str], password: str | None = None) -> CommandOutput:
    items: list[dict[str, Any]] = []
    failures: list[DoreaderError] = []
    warnings: list[str] = []
    next_steps: list[str] = []
    for raw in raw_paths:
        try:
            detection = detect_file(raw)
        except UsageError as exc:
            failures.append(exc)
            items.append({"path": str(resolve_input(raw)), "error": exc.to_dict()})
            continue
        if not detection.supported:
            error = unsupported_error(detection)
            failures.append(error)
            entry = detection.to_dict()
            entry["error"] = error.to_dict()
            items.append(entry)
            continue
        entry = detection.to_dict()
        if not detection.extension_ok:
            warnings.append(
                f"{detection.path.name}: ekstensi '{detection.extension}' tidak sesuai dengan "
                f"format sebenarnya ({detection.format})."
            )
        if detection.format in ("pdf", "docx"):
            try:
                if detection.format == "pdf":
                    from .pdf.inspect import inspect_pdf

                    inspection = inspect_pdf(detection, password=password)
                else:
                    from .docx.inspect import inspect_docx

                    inspection = inspect_docx(detection)
            except DoreaderError as exc:
                failures.append(exc)
                entry["error"] = exc.to_dict()
                items.append(entry)
                continue
            entry.update(inspection.fields)
            warnings.extend(f"{detection.path.name}: {w}" for w in inspection.warnings)
            next_steps.extend(inspection.next)
        items.append(entry)
    if len(failures) == len(raw_paths):
        # Prioritaskan error format (kode 3) agar exit code deterministik.
        non_usage = [err for err in failures if err.code != int(ExitCode.USAGE)]
        raise (non_usage or failures)[0]
    for error in failures:
        warnings.append(f"Gagal: {error.message}")
    summary = {
        "total": len(raw_paths),
        "supported": len(raw_paths) - len(failures),
        "failed": len(failures),
    }
    status = "partial" if failures else "ok"
    if failures:
        next_steps = ["doreader inspect <path-yang-didukung> --format json"]
    return CommandOutput(
        data={"files": items, **summary},
        markdown=_render_inspect_markdown(items, warnings, summary),
        warnings=warnings,
        next=next_steps,
        status=status,
    )


def _cmd_inspect(args: argparse.Namespace) -> CommandOutput:
    paths = list(args.paths)
    password = getattr(args, "password", None)
    if len(paths) == 1:
        return _inspect_single(paths[0], password)
    return _inspect_many(paths, password)


def _load_supported_command(args: argparse.Namespace, command: str):
    del command  # command name reserved for future command-specific hints
    detection = detect_file(args.file)
    if not detection.supported:
        raise unsupported_error(detection)
    return detection


def _load_pdf_command(args: argparse.Namespace, command: str):
    detection = _load_supported_command(args, command)
    if detection.format != "pdf":
        raise CapabilityUnavailableError(
            f"Dukungan DOCX untuk perintah '{command}' belum diimplementasikan.",
            hint=(
                "Perintah ini khusus PDF. Untuk DOCX gunakan 'doreader read', 'text', "
                "'tables', 'metadata', 'outline', atau 'images'."
            ),
            next=[
                f'doreader read "{detection.path}" --format json',
                "doreader doctor",
            ],
        )
    return detection


def _cmd_text(args: argparse.Namespace) -> CommandOutput:
    detection = _load_supported_command(args, "text")
    if detection.format == "docx":
        from .docx.text import run_text_command as run_docx_text_command

        return run_docx_text_command(
            detection,
            pages_spec=args.pages,
            mode=args.mode,
            max_chars=args.max_chars,
            password=args.password,
            tracked_changes=args.tracked_changes,
        )
    from .pdf.text import run_text_command

    return run_text_command(
        detection,
        pages_spec=args.pages,
        mode=args.mode,
        max_chars=args.max_chars,
        password=args.password,
    )


def _cmd_metadata(args: argparse.Namespace) -> CommandOutput:
    detection = _load_supported_command(args, "metadata")
    if detection.format == "docx":
        from .docx.metadata import run_metadata_command as run_docx_metadata_command

        return run_docx_metadata_command(detection, password=args.password)
    from .pdf.metadata import run_metadata_command

    return run_metadata_command(detection, password=args.password)


def _cmd_outline(args: argparse.Namespace) -> CommandOutput:
    detection = _load_supported_command(args, "outline")
    if detection.format == "docx":
        from .docx.outline import run_outline_command as run_docx_outline_command

        return run_docx_outline_command(detection, password=args.password)
    from .pdf.outline import run_outline_command

    return run_outline_command(detection, password=args.password)


def _cmd_tables(args: argparse.Namespace) -> CommandOutput:
    detection = _load_supported_command(args, "tables")
    if detection.format == "docx":
        from .docx.tables import run_tables_command as run_docx_tables_command

        return run_docx_tables_command(
            detection,
            pages_spec=args.pages,
            out_dir=args.out,
            output_format=args.format,
            password=args.password,
            tracked_changes=args.tracked_changes,
        )
    from .pdf.tables import run_tables_command

    return run_tables_command(
        detection,
        pages_spec=args.pages,
        out_dir=args.out,
        output_format=args.format,
        password=args.password,
    )


def _cmd_pages(args: argparse.Namespace) -> CommandOutput:
    from .pdf.pages import run_pages_command

    detection = _load_pdf_command(args, "pages")
    return run_pages_command(
        detection,
        pages_spec=args.pages,
        dpi=args.dpi,
        out_dir=args.out,
        password=args.password,
    )


def _cmd_images(args: argparse.Namespace) -> CommandOutput:
    detection = _load_supported_command(args, "images")
    if detection.format == "docx":
        from .docx.images import run_images_command as run_docx_images_command

        return run_docx_images_command(
            detection,
            pages_spec=args.pages,
            out_dir=args.out,
            ocr_images=args.ocr_images,
            password=args.password,
            lang=args.lang,
        )
    from .pdf.images import run_images_command

    return run_images_command(
        detection,
        pages_spec=args.pages,
        out_dir=args.out,
        ocr_images=args.ocr_images,
        password=args.password,
    )


def _cmd_ocr(args: argparse.Namespace) -> CommandOutput:
    from .pdf.ocr import run_ocr_command

    detection = _load_pdf_command(args, "ocr")
    return run_ocr_command(
        detection,
        pages_spec=args.pages,
        lang=args.lang,
        out_dir=args.out,
        force=args.force,
        dpi=args.dpi,
        password=args.password,
    )


def _cmd_read(args: argparse.Namespace) -> CommandOutput:
    from .pipeline.read import run_read_pipeline

    detection = _load_supported_command(args, "read")
    return run_read_pipeline(
        detection,
        out_dir=args.out,
        pages_spec=args.pages,
        ocr_mode=args.ocr,
        lang=args.lang,
        tables_enabled=args.tables,
        images_enabled=args.images,
        max_chars=args.max_chars,
        password=args.password,
        tracked_changes=args.tracked_changes,
    )


def _cmd_batch(args: argparse.Namespace) -> CommandOutput:
    from .pipeline.batch import run_batch_command

    return run_batch_command(
        inputs=args.inputs,
        out_dir=args.out,
        tasks_spec=args.tasks,
        jobs=args.jobs,
        resume=args.resume,
        recursive=args.recursive,
        continue_on_error=args.continue_on_error,
        fail_fast=args.fail_fast,
    )


def _cmd_not_implemented(args: argparse.Namespace) -> CommandOutput:
    command = getattr(args, "command", "cli")
    raise CapabilityUnavailableError(
        f"Perintah '{command}' belum diimplementasikan pada milestone ini.",
        hint="Semua perintah yang terdaftar sudah aktif. Jalankan 'doreader --help'.",
        next=["doreader doctor", "doreader --help"],
    )


_HANDLERS: dict[str, Callable[[argparse.Namespace], CommandOutput]] = {
    "doctor": _cmd_doctor,
    "inspect": _cmd_inspect,
    "read": _cmd_read,
    "text": _cmd_text,
    "tables": _cmd_tables,
    "metadata": _cmd_metadata,
    "outline": _cmd_outline,
    "images": _cmd_images,
    "pages": _cmd_pages,
    "ocr": _cmd_ocr,
    "batch": _cmd_batch,
}


# ---------------------------------------------------------------------------
# Entry point helpers
# ---------------------------------------------------------------------------


def _force_utf8_stdio() -> None:
    """Force UTF-8 on stdout/stderr (important on Windows, including redirected output)."""

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def _configure_logging() -> None:
    level_name = os.environ.get("DOREADER_LOG", "WARNING").upper()
    level = getattr(logging, level_name, logging.WARNING)
    root = logging.getLogger("doreader")
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("doreader: %(levelname)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False


def _peek_format(argv: Sequence[str]) -> str:
    fmt = "md"
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--format" and index + 1 < len(argv):
            fmt = "json" if argv[index + 1] == "json" else "md"
            index += 2
            continue
        if token.startswith("--format="):
            fmt = "json" if token.split("=", 1)[1] == "json" else "md"
        index += 1
    return fmt


def _peek_command(argv: Sequence[str]) -> str:
    skip_next = False
    for token in argv:
        if skip_next:
            skip_next = False
            continue
        if token in ("--format", "--log-level"):
            skip_next = True
            continue
        if token.startswith("-"):
            continue
        return token if token in COMMAND_NAMES else "cli"
    return "cli"


def _default_next_for(code: int) -> list[str]:
    """Executable fallback next-steps so every CLI error has an actionable ``next``."""

    if code == int(ExitCode.USAGE):
        return ["doreader --help", "doreader doctor"]
    if code == int(ExitCode.UNSUPPORTED):
        return ["doreader inspect --help", "doreader doctor"]
    if code == int(ExitCode.MISSING_DEPENDENCY):
        return ["doreader doctor"]
    if code == int(ExitCode.PARTIAL):
        return ["doreader batch --help"]
    return ["doreader doctor"]


def _emit_error(command: str, error: DoreaderError, fmt: str) -> int:
    logger.debug("Error [%s] pada perintah %s: %s", error.code, command, error.message)
    if not error.next:
        error.next = _default_next_for(error.code)
    envelope = make_envelope(
        command,
        status="error",
        data=None,
        source=error.source,
        warnings=[],
        next=error.next,
        error=error,
    )
    if fmt == "json":
        print(render_json(envelope))
    else:
        sys.stdout.write(render_error_markdown(error))
    return int(error.code)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point. Returns the process exit code."""

    _force_utf8_stdio()
    _configure_logging()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    requested_format = _peek_format(raw_argv)
    command_hint = _peek_command(raw_argv)
    parser = build_parser()

    try:
        args = parser.parse_args(raw_argv)
    except SystemExit as exc:  # --help / --version
        code = exc.code if isinstance(exc.code, int) else int(ExitCode.OK)
        return code
    except DoreaderError as exc:
        return _emit_error(command_hint, exc, requested_format)

    command = getattr(args, "command", None)
    if not command:
        parser.print_help()
        return int(ExitCode.OK)

    fmt = "json" if getattr(args, "format", "md") == "json" else "md"
    handler = _HANDLERS.get(command, _cmd_not_implemented)
    try:
        output = handler(args)
    except DoreaderError as exc:
        return _emit_error(command, exc, fmt)
    except Exception as exc:  # noqa: BLE001 - last-resort structured error
        logger.exception("Kesalahan tak terduga pada perintah %s", command)
        internal = DoreaderError(
            f"Terjadi kesalahan internal: {type(exc).__name__}: {exc}",
            code=ExitCode.UNEXPECTED,
            hint=(
                "Jalankan ulang dengan DOREADER_LOG=DEBUG untuk detail, "
                "lalu laporkan bug bila berlanjut."
            ),
            next=["doreader doctor"],
        )
        return _emit_error(command, internal, fmt)

    envelope = make_envelope(
        command,
        status=output.status,
        data=output.data,
        source=output.source,
        warnings=output.warnings,
        next=output.next,
        error=None,
    )
    if fmt == "json":
        print(render_json(envelope))
    else:
        markdown = output.markdown
        sys.stdout.write(markdown if markdown.endswith("\n") else markdown + "\n")
    if output.status == "ok":
        return int(ExitCode.OK)
    return int(ExitCode.PARTIAL)


if __name__ == "__main__":
    raise SystemExit(main())
