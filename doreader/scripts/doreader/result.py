"""Output contract for doreader: exit codes, structured errors, envelopes.

See PRD Bagian 6.5 and ``references/output-schema.md``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

SCHEMA_VERSION = "1.0"
COMMAND_NAMES: tuple[str, ...] = (
    "doctor",
    "inspect",
    "read",
    "text",
    "tables",
    "metadata",
    "outline",
    "images",
    "pages",
    "ocr",
    "batch",
)


class ExitCode(IntEnum):
    """Process exit codes (PRD Bagian 6.5)."""

    OK = 0
    UNEXPECTED = 1
    USAGE = 2
    UNSUPPORTED = 3
    PARTIAL = 4
    MISSING_DEPENDENCY = 5


@dataclass(frozen=True)
class SourceInfo:
    """Information about the input file an envelope refers to."""

    path: str | None = None
    format: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "format": self.format,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
        }


class DoreaderError(Exception):
    """Structured, user-facing error with an exit code, hint and next steps."""

    def __init__(
        self,
        message: str,
        *,
        code: int = int(ExitCode.UNEXPECTED),
        hint: str = "",
        next: list[str] | None = None,
        details: dict[str, Any] | None = None,
        source: SourceInfo | dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = int(code)
        self.message = message
        self.hint = hint
        self.next = list(next or [])
        self.details = details
        # Envelope-level source info; not part of the error object itself.
        self.source = source

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
            "next": list(self.next),
            "details": self.details,
        }


class UsageError(DoreaderError):
    """Invalid CLI arguments or invalid input path (exit code 2)."""

    def __init__(
        self,
        message: str,
        *,
        hint: str = "",
        next: list[str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ExitCode.USAGE,
            hint=hint,
            next=next,
            details=details,
        )


class UnsupportedInputError(DoreaderError):
    """Unsupported, corrupted, encrypted or empty input (exit code 3)."""

    def __init__(
        self,
        message: str,
        *,
        hint: str = "",
        next: list[str] | None = None,
        details: dict[str, Any] | None = None,
        source: SourceInfo | dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ExitCode.UNSUPPORTED,
            hint=hint,
            next=next,
            details=details,
            source=source,
        )


class MissingDependencyError(DoreaderError):
    """A required package or OCR backend is not available (exit code 5)."""

    def __init__(
        self,
        message: str,
        *,
        hint: str = "",
        next: list[str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ExitCode.MISSING_DEPENDENCY,
            hint=hint,
            next=next,
            details=details,
        )


class CapabilityUnavailableError(DoreaderError):
    """A capability (e.g. a command not yet implemented) is unavailable (exit code 5)."""

    def __init__(
        self,
        message: str,
        *,
        hint: str = "",
        next: list[str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ExitCode.MISSING_DEPENDENCY,
            hint=hint,
            next=next,
            details=details,
        )


@dataclass
class CommandOutput:
    """What a command handler returns on success (or partial success)."""

    data: Any
    markdown: str
    source: SourceInfo | dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    next: list[str] = field(default_factory=list)
    status: str = "ok"


def make_envelope(
    command: str,
    *,
    status: str,
    data: Any = None,
    source: SourceInfo | dict[str, Any] | None = None,
    warnings: list[str] | None = None,
    next: list[str] | None = None,
    error: DoreaderError | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the canonical JSON envelope for any command (success or error)."""

    if status not in ("ok", "partial", "error"):
        raise ValueError(f"Status envelope tidak dikenal: {status!r}")
    if isinstance(source, SourceInfo):
        source_dict: dict[str, Any] | None = source.to_dict()
    else:
        source_dict = source
    if isinstance(error, DoreaderError):
        error_dict: dict[str, Any] | None = error.to_dict()
    else:
        error_dict = error
    return {
        "schema_version": SCHEMA_VERSION,
        "command": command,
        "status": status,
        "source": source_dict,
        "data": data,
        "warnings": list(warnings or []),
        "next": list(next or []),
        "error": error_dict,
    }


def render_json(envelope: dict[str, Any]) -> str:
    """Render an envelope as compact single-line UTF-8 JSON (NFR-07 token efficiency)."""

    return json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))


def render_error_markdown(error: DoreaderError | dict[str, Any]) -> str:
    """Render an error as a compact, human/agent-readable Markdown block."""

    err = error.to_dict() if isinstance(error, DoreaderError) else error
    lines = [
        f"doreader: ERROR (kode {err.get('code')})",
        f"Pesan     : {err.get('message', '')}",
    ]
    hint = err.get("hint") or ""
    if hint:
        lines.append(f"Petunjuk  : {hint}")
    steps = err.get("next") or []
    if steps:
        lines.append("Langkah berikutnya:")
        lines.extend(f"  - {step}" for step in steps)
    return "\n".join(lines) + "\n"
