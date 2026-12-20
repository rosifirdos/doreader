"""Detect real document formats from file content (magic bytes), never extension alone."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .result import SourceInfo, UnsupportedInputError, UsageError
from .util.hashing import sha256_file
from .util.paths import resolve_input

PDF_MAGIC = b"%PDF-"
ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
OLE_SCAN_LIMIT = 1024 * 1024  # 1 MiB is enough to locate OLE directory stream names in practice

SUPPORTED_FORMATS: tuple[str, ...] = ("pdf", "docx")

EXTENSION_FORMATS: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".xlsx": "xlsx",
    ".xls": "xls",
    ".pptx": "pptx",
    ".ppt": "ppt",
    ".zip": "zip",
    ".rtf": "rtf",
    ".txt": "text",
    ".html": "html",
    ".htm": "html",
}

FORMAT_LABELS: dict[str, str] = {
    "pdf": "PDF",
    "docx": "DOCX (Word)",
    "xlsx": "XLSX (Excel)",
    "pptx": "PPTX (PowerPoint)",
    "doc": "DOC (Word format lama)",
    "xls": "XLS (Excel format lama)",
    "ppt": "PPT (PowerPoint format lama)",
    "office-encrypted": "dokumen Office terenkripsi",
    "ole": "kontainer OLE",
    "ooxml": "OOXML tidak dikenal",
    "zip": "arsip ZIP",
    "corrupt-zip": "arsip ZIP rusak",
    "rtf": "RTF",
    "html": "HTML",
    "text": "teks biasa",
    "empty": "file kosong",
    "unknown": "tidak dikenal",
}

_OLE_HINTS: tuple[tuple[str, bytes], ...] = (
    ("office-encrypted", "EncryptedPackage".encode("utf-16le")),
    ("doc", "WordDocument".encode("utf-16le")),
    ("xls", "Workbook".encode("utf-16le")),
    ("ppt", "PowerPoint Document".encode("utf-16le")),
)


@dataclass(frozen=True)
class Detection:
    """Result of inspecting a file's real format from its bytes."""

    path: Path
    format: str
    supported: bool
    size_bytes: int
    sha256: str
    extension: str
    extension_ok: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "format": self.format,
            "format_label": FORMAT_LABELS.get(self.format, self.format),
            "supported": self.supported,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "extension": self.extension,
            "extension_ok": self.extension_ok,
        }

    def to_source(self) -> SourceInfo:
        return SourceInfo(
            path=str(self.path),
            format=self.format,
            size_bytes=self.size_bytes,
            sha256=self.sha256,
        )


def _detect_zip(path: Path) -> str:
    import zipfile

    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except (zipfile.BadZipFile, OSError):
        return "corrupt-zip"
    names_set = set(names)
    if "[Content_Types].xml" not in names_set:
        return "zip"
    if "word/document.xml" in names_set:
        return "docx"
    if any(name.startswith("xl/") for name in names):
        return "xlsx"
    if any(name.startswith("ppt/") for name in names):
        return "pptx"
    return "ooxml"


def _detect_ole(path: Path) -> str:
    with open(path, "rb") as handle:
        chunk = handle.read(OLE_SCAN_LIMIT)
    for fmt, needle in _OLE_HINTS:
        if needle in chunk:
            return fmt
    return "ole"


def _looks_like_text(head: bytes) -> bool:
    sample = head[:512]
    if not sample or b"\x00" in sample:
        return False
    printable = sum(1 for byte in sample if 32 <= byte < 127 or byte in (9, 10, 13))
    return printable / len(sample) >= 0.9


def detect_format(path: Path) -> str:
    """Return the detected format identifier for an existing file."""

    with open(path, "rb") as handle:
        head = handle.read(4096)
    if not head:
        return "empty"
    if head.startswith(PDF_MAGIC) or PDF_MAGIC in head[:1024]:
        return "pdf"
    if head.startswith(ZIP_MAGICS):
        return _detect_zip(path)
    if head.startswith(OLE_MAGIC):
        return _detect_ole(path)
    stripped = head.lstrip()
    lowered = stripped.lower()
    if lowered.startswith(b"{\\rtf"):
        return "rtf"
    if lowered.startswith(b"<!doctype html") or lowered.startswith(b"<html"):
        return "html"
    if _looks_like_text(head):
        return "text"
    return "unknown"


def detect_file(path: str | Path) -> Detection:
    """Validate + detect a single input path.

    Raises UsageError (exit code 2) when the path is missing or is a folder.
    """

    resolved = resolve_input(path)
    if not resolved.exists():
        raise UsageError(
            f"File tidak ditemukan: {resolved}",
            hint="Periksa kembali path file yang diberikan.",
        )
    if resolved.is_dir():
        raise UsageError(
            f"Path adalah folder, bukan file: {resolved}",
            hint="Berikan path ke file dokumen (.pdf atau .docx).",
        )
    size_bytes = resolved.stat().st_size
    fmt = detect_format(resolved)
    digest = sha256_file(resolved)
    extension = resolved.suffix.lower()
    expected = EXTENSION_FORMATS.get(extension)
    extension_ok = expected is None or expected == fmt
    return Detection(
        path=resolved,
        format=fmt,
        supported=fmt in SUPPORTED_FORMATS,
        size_bytes=size_bytes,
        sha256=digest,
        extension=extension,
        extension_ok=extension_ok,
    )


def hint_for_format(fmt: str) -> str:
    """Return an actionable hint for an unsupported format."""

    if fmt == "doc":
        return (
            "Format .doc lama tidak didukung. Simpan ulang sebagai .docx di Word/LibreOffice, "
            "lalu jalankan lagi."
        )
    if fmt == "office-encrypted":
        return (
            "Dokumen Office terenkripsi tidak dapat dibuka tanpa password. Simpan ulang tanpa "
            "enkripsi terlebih dahulu."
        )
    if fmt == "empty":
        return "File kosong (0 byte). Pastikan file tidak gagal terunduh atau tersalin."
    if fmt == "corrupt-zip":
        return "Arsip ZIP/DOCX rusak atau tidak lengkap. Minta salinan file yang utuh."
    if fmt in ("pptx", "ppt"):
        return (
            "doreader v1.0 hanya mendukung PDF dan DOCX. "
            "Ekspor presentasi ke PDF terlebih dahulu."
        )
    if fmt in ("xlsx", "xls"):
        return (
            "doreader v1.0 hanya mendukung PDF dan DOCX. "
            "Ekspor spreadsheet ke PDF terlebih dahulu."
        )
    return "doreader v1.0 hanya mendukung PDF dan DOCX. Konversi ke PDF terlebih dahulu."


def unsupported_error(det: Detection) -> UnsupportedInputError:
    """Build the canonical exit-code-3 error for an unsupported detection."""

    if det.format == "empty":
        message = f"File kosong (0 byte): {det.path.name}"
    elif det.format == "corrupt-zip":
        message = f"File ZIP/DOCX rusak atau tidak lengkap: {det.path.name}"
    else:
        label = FORMAT_LABELS.get(det.format, det.format)
        message = f"Format '{det.format}' ({label}) tidak didukung: {det.path.name}"
    return UnsupportedInputError(
        message,
        hint=hint_for_format(det.format),
        next=["doreader doctor"],
        details={"format": det.format, "path": str(det.path)},
        source=det.to_source(),
    )
