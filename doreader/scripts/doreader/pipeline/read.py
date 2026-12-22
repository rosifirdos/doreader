"""Shared single-document ``read`` pipeline used by both ``read`` and ``batch``.

Keeping one entry point here guarantees that a batch bundle is produced by the
exact same code path as ``doreader read`` (single source of truth, E7).
"""

from __future__ import annotations

from pathlib import Path

from ..detect import Detection
from ..result import CommandOutput
from ..util.text import DEFAULT_MAX_CHARS


def run_read_pipeline(
    detection: Detection,
    *,
    out_dir: str | Path | None = None,
    pages_spec: str | None = None,
    ocr_mode: str = "auto",
    lang: str = "id+en",
    tables_enabled: bool = True,
    images_enabled: bool = False,
    metadata_enabled: bool = True,
    content_enabled: bool = True,
    ocr_images: bool = False,
    max_chars: int = DEFAULT_MAX_CHARS,
    password: str | None = None,
    tracked_changes: str = "final",
) -> CommandOutput:
    """Run the PDF or DOCX read pipeline for an already-detected document."""

    if detection.format == "docx":
        from .docx_bundle import run_read_docx_command

        return run_read_docx_command(
            detection,
            out_dir=out_dir,
            pages_spec=pages_spec,
            ocr_mode=ocr_mode,
            tables_enabled=tables_enabled,
            images_enabled=images_enabled,
            metadata_enabled=metadata_enabled,
            content_enabled=content_enabled,
            ocr_images=ocr_images,
            lang=lang,
            max_chars=max_chars,
            password=password,
            tracked_changes=tracked_changes,
        )

    from .bundle import run_read_command

    return run_read_command(
        detection,
        pages_spec=pages_spec,
        out_dir=out_dir,
        ocr_mode=ocr_mode,
        lang=lang,
        tables_enabled=tables_enabled,
        images_enabled=images_enabled,
        metadata_enabled=metadata_enabled,
        content_enabled=content_enabled,
        max_chars=max_chars,
        password=password,
    )
