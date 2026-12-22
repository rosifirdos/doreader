"""Shared PDF opening, password handling and auto-repair helpers."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..result import (
    DoreaderError,
    MissingDependencyError,
    UnsupportedInputError,
)

_PYMUPDF: Any | None = None
_PYMUPDF_LOADED = False
_PYMUPDF_LOCK = threading.Lock()


def _load_pymupdf() -> Any | None:
    """Import PyMuPDF lazily (keeps CLI startup fast for non-PDF commands).

    The lock makes the lazy import safe for ``batch --jobs N`` workers that may
    load it concurrently.
    """

    global _PYMUPDF, _PYMUPDF_LOADED
    if _PYMUPDF_LOADED:
        return _PYMUPDF
    with _PYMUPDF_LOCK:
        if _PYMUPDF_LOADED:
            return _PYMUPDF
        try:  # PyMuPDF >= 1.24 exposes ``pymupdf``; older builds expose ``fitz``.
            import pymupdf  # type: ignore[import-not-found]

            _PYMUPDF = pymupdf
        except ImportError:  # pragma: no cover - depends on installed PyMuPDF version
            try:
                import fitz  # type: ignore[import-not-found]

                _PYMUPDF = fitz
            except ImportError:  # pragma: no cover
                _PYMUPDF = None
        _PYMUPDF_LOADED = True
    return _PYMUPDF


def require_pymupdf() -> Any:
    """Return the PyMuPDF module or raise a structured exit-code-5 error."""

    pymupdf_module = _load_pymupdf()
    if pymupdf_module is None:
        raise MissingDependencyError(
            "Pustaka PyMuPDF belum terpasang; perintah PDF tidak dapat dijalankan.",
            hint="Jalankan: pip install -r requirements.txt",
            next=["pip install -r requirements.txt", "doreader doctor"],
            details={"package": "PyMuPDF"},
        )
    # Keep MuPDF's internal diagnostics off stderr; doreader reports structured warnings.
    tools = getattr(pymupdf_module, "TOOLS", None)
    if tools is not None:
        try:
            tools.mupdf_display_errors(False)
            tools.mupdf_display_warnings(False)
        except Exception:  # pragma: no cover - defensive across PyMuPDF versions
            pass
    return pymupdf_module


@dataclass
class OpenedPdf:
    """An open PyMuPDF document plus the facts gathered while opening it."""

    doc: Any
    detection: Detection
    encrypted: bool
    locked: bool
    repaired: bool

    def close(self) -> None:
        try:
            self.doc.close()
        except Exception:  # pragma: no cover - closing must never mask results
            pass


def corrupt_pdf_error(detection: Detection, *, reason: str = "corrupt") -> UnsupportedInputError:
    """Canonical exit-code-3 error for a PDF that cannot be opened or parsed."""

    return UnsupportedInputError(
        f"PDF rusak dan tidak dapat dipulihkan: {detection.path.name}",
        hint="Minta salinan file yang utuh atau konversi ulang dokumen ke PDF.",
        next=["doreader doctor"],
        details={"format": "pdf", "path": str(detection.path), "reason": reason},
        source=detection.to_source(),
    )


def password_error(
    detection: Detection,
    *,
    command: str,
    reason: str,
) -> UnsupportedInputError:
    """Structured exit-code-3 error for missing or wrong PDF passwords.

    The supplied password is never included in the message, hint, details or next steps.
    """

    path = str(detection.path)
    source = detection.to_source()
    if reason == "password-required":
        message = f"PDF terenkripsi membutuhkan password: {detection.path.name}"
        hint = "Berikan password PDF lewat opsi --password."
        next_steps = [f'doreader {command} "{path}" --password <PASSWORD>']
    else:
        message = f"Password PDF salah: {detection.path.name}"
        hint = (
            "Periksa kembali password PDF lalu coba lagi. Password hanya diterima lewat "
            "flag --password dan tidak pernah disimpan."
        )
        next_steps = [f'doreader {command} "{path}" --password <PASSWORD>']
    return UnsupportedInputError(
        message,
        hint=hint,
        next=next_steps,
        details={"format": "pdf", "encrypted": True, "reason": reason},
        source=source,
    )


def _open_with_repair(pymupdf_module: Any, path: Path) -> tuple[Any, bool]:
    """Open a PDF, falling back to in-memory repair strategies for light damage."""

    try:
        return pymupdf_module.open(str(path)), False
    except Exception:
        pass

    try:
        data = path.read_bytes()
    except OSError:
        return None, False

    candidates: list[bytes] = []
    header_index = data.find(b"%PDF-")
    if header_index > 0:
        candidates.append(data[header_index:])
    candidates.append(data)
    stripped = data.rstrip()
    if not stripped.endswith(b"%%EOF"):
        candidates.append(data + b"\n%%EOF\n")
        if header_index > 0:
            candidates.append(data[header_index:] + b"\n%%EOF\n")

    for candidate in candidates:
        try:
            doc = pymupdf_module.open(stream=candidate, filetype="pdf")
            return doc, True
        except Exception:
            continue
    return None, False


def open_pdf(
    detection: Detection,
    *,
    command: str,
    password: str | None = None,
    allow_locked: bool = False,
) -> OpenedPdf:
    """Open a PDF with password support and automatic repair of light corruption.

    - Missing password: raises exit-code-3 error unless ``allow_locked`` is True,
      in which case an unauthenticated document handle is returned (used by inspect).
    - Wrong password: always raises a structured exit-code-3 error.
    - Unrecoverable corruption: raises a structured exit-code-3 error.
    """

    pymupdf_module = require_pymupdf()
    doc, fallback_used = _open_with_repair(pymupdf_module, detection.path)
    if doc is None:
        raise corrupt_pdf_error(detection)

    repaired = fallback_used or bool(getattr(doc, "is_repaired", False))
    try:
        needs_pass = bool(getattr(doc, "needs_pass", False))
    except Exception:
        _safe_close(doc)
        raise corrupt_pdf_error(detection) from None
    encrypted = needs_pass or bool(getattr(doc, "is_encrypted", False))
    locked = False

    if needs_pass:
        if password is not None:
            try:
                authenticated = bool(doc.authenticate(password))
            except Exception:
                authenticated = False
            if not authenticated:
                _safe_close(doc)
                raise password_error(detection, command=command, reason="wrong-password")
        elif allow_locked:
            locked = True
        else:
            _safe_close(doc)
            raise password_error(detection, command=command, reason="password-required")

    return OpenedPdf(
        doc=doc,
        detection=detection,
        encrypted=encrypted,
        locked=locked,
        repaired=repaired,
    )


def _safe_close(doc: Any) -> None:
    try:
        doc.close()
    except Exception:  # pragma: no cover
        pass


def pdf_version(doc: Any, detection: Detection) -> str | None:
    """Return the PDF version string such as ``"1.7"`` (best effort)."""

    try:
        metadata = doc.metadata or {}
        fmt = metadata.get("format") or ""
        match = re.search(r"(\d+\.\d+)", fmt)
        if match:
            return match.group(1)
    except Exception:
        pass
    try:
        with open(detection.path, "rb") as handle:
            head = handle.read(1024)
        match = re.search(rb"%PDF-(\d+\.\d+)", head)
        if match:
            return match.group(1).decode("ascii")
    except OSError:
        pass
    return None


def clean_metadata_value(value: Any) -> str | None:
    """Normalise metadata values: strip whitespace, map empty strings to None."""

    if value is None:
        return None
    text = str(value).strip()
    return text or None


def ensure_pdf_document(opened: OpenedPdf, *, command: str) -> None:
    """Raise a structured error when a PDF unexpectedly fails to be accessible."""

    if opened.locked:
        raise password_error(opened.detection, command=command, reason="password-required")


def wrap_pdf_error(exc: Exception, detection: Detection) -> DoreaderError:
    """Convert an unexpected PyMuPDF parsing exception into a structured error."""

    return corrupt_pdf_error(detection)


def with_markdown_notices(
    markdown: str,
    *,
    warnings: list[str] | None = None,
    next_steps: list[str] | None = None,
) -> str:
    """Append human-readable warnings/next steps to Markdown output (JSON keeps them separate)."""

    parts = [markdown.rstrip("\n")]
    if warnings:
        parts.append("Peringatan:\n" + "\n".join(f"- {warning}" for warning in warnings))
    if next_steps:
        parts.append("Langkah berikutnya:\n" + "\n".join(f"- {step}" for step in next_steps))
    return "\n\n".join(parts) + "\n"
