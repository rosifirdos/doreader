"""DOCX metadata extraction: core, extended app and custom document properties."""

from __future__ import annotations

from typing import Any

from ..detect import Detection
from ..pdf.common import with_markdown_notices
from ..result import CommandOutput
from .common import (
    CP,
    DC,
    DCTERMS,
    OpenedDocx,
    local_name,
    open_docx,
)

_APP_NS = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"

CORE_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("title", DC, "title"),
    ("subject", DC, "subject"),
    ("creator", DC, "creator"),
    ("keywords", CP, "keywords"),
    ("description", DC, "description"),
    ("category", CP, "category"),
    ("created", DCTERMS, "created"),
    ("modified", DCTERMS, "modified"),
    ("last_modified_by", CP, "lastModifiedBy"),
    ("revision", CP, "revision"),
    ("last_printed", CP, "lastPrinted"),
    ("content_status", CP, "contentStatus"),
)

_APP_FIELDS: dict[str, str] = {
    "Company": "company",
    "Application": "application",
    "AppVersion": "app_version",
    "Pages": "pages",
    "Words": "words",
    "Characters": "characters",
    "Paragraphs": "paragraphs",
    "Lines": "lines",
    "Manager": "manager",
    "Template": "template",
    "TotalTime": "total_time",
    "DocSecurity": "doc_security",
}


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_core(root: Any | None) -> dict[str, Any]:
    values: dict[str, Any] = {key: None for key, _, _ in CORE_FIELDS}
    if root is None:
        return values
    for key, namespace, local in CORE_FIELDS:
        node = root.find(f"{{{namespace}}}{local}")
        if node is not None:
            values[key] = _clean(node.text)
    return values


def _parse_app(root: Any | None) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if root is None:
        return values
    for node in root:
        if not isinstance(node.tag, str):
            continue
        key = _APP_FIELDS.get(local_name(node.tag))
        if key is None:
            continue
        text = _clean(node.text)
        if key in {
            "pages",
            "words",
            "characters",
            "paragraphs",
            "lines",
            "total_time",
            "doc_security",
        }:
            try:
                values[key] = int(text) if text is not None else None
            except ValueError:
                values[key] = text
        else:
            values[key] = text
    return values


def _custom_value(node: Any) -> Any:
    value_node = None
    for child in node:
        if isinstance(child.tag, str):
            value_node = child
            break
    if value_node is None:
        return None
    type_name = local_name(value_node.tag)
    text = value_node.text or ""
    stripped = text.strip()
    if type_name == "bool":
        lowered = stripped.lower()
        if lowered in ("true", "1"):
            return True
        if lowered in ("false", "0"):
            return False
        return stripped
    if type_name in {"i1", "i2", "i4", "i8", "int", "ui1", "ui2", "ui4", "ui8", "uint"}:
        try:
            return int(stripped)
        except ValueError:
            return stripped
    if type_name in {"r4", "r8", "decimal", "float"}:
        try:
            return float(stripped)
        except ValueError:
            return stripped
    if type_name == "empty":
        return None
    return stripped


def _parse_custom(root: Any | None) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if root is None:
        return values
    for node in root:
        if not isinstance(node.tag, str) or local_name(node.tag) != "property":
            continue
        name = node.get("name")
        if not name:
            continue
        values[name] = _custom_value(node)
    return values


def extract_docx_metadata(opened: OpenedDocx) -> dict[str, Any]:
    """Return the canonical DOCX metadata payload."""

    core = _parse_core(opened.read_xml("docProps/core.xml"))
    app = _parse_app(opened.read_xml("docProps/app.xml"))
    custom = _parse_custom(opened.read_xml("docProps/custom.xml"))
    return {
        "format": "docx",
        "title": core.get("title"),
        "subject": core.get("subject"),
        "creator": core.get("creator"),
        "keywords": core.get("keywords"),
        "created": core.get("created"),
        "modified": core.get("modified"),
        "last_modified_by": core.get("last_modified_by"),
        "revision": core.get("revision"),
        "company": app.get("company"),
        "application": app.get("application"),
        "app_version": app.get("app_version"),
        "category": core.get("category"),
        "description": core.get("description"),
        "content_status": core.get("content_status"),
        "last_printed": core.get("last_printed"),
        "core": core,
        "app": app,
        "custom": custom,
    }


def inspect_metadata_summary(data: dict[str, Any]) -> dict[str, Any]:
    """Compact metadata summary embedded in ``inspect`` DOCX output."""

    return {
        "title": data.get("title"),
        "subject": data.get("subject"),
        "creator": data.get("creator"),
        "keywords": data.get("keywords"),
        "created": data.get("created"),
        "modified": data.get("modified"),
        "last_modified_by": data.get("last_modified_by"),
        "revision": data.get("revision"),
        "company": data.get("company"),
        "application": data.get("application"),
    }


def _display(value: Any) -> str:
    return "-" if value is None or value == "" else str(value)


def render_docx_metadata_markdown(data: dict[str, Any]) -> str:
    lines = [
        "doreader metadata",
        "Format        : DOCX",
        f"Judul         : {_display(data.get('title'))}",
        f"Subjek        : {_display(data.get('subject'))}",
        f"Pembuat       : {_display(data.get('creator'))}",
        f"Kata kunci    : {_display(data.get('keywords'))}",
        f"Dibuat        : {_display(data.get('created'))}",
        f"Dimodifikasi  : {_display(data.get('modified'))}",
        f"Diubah oleh   : {_display(data.get('last_modified_by'))}",
        f"Revisi        : {_display(data.get('revision'))}",
        f"Perusahaan    : {_display(data.get('company'))}",
        f"Aplikasi      : {_display(data.get('application'))}",
    ]
    custom = data.get("custom") or {}
    if custom:
        lines.append("Properti kustom:")
        for key, value in custom.items():
            lines.append(f"  {key}: {_display(value)}")
    else:
        lines.append("Properti kustom: -")
    return "\n".join(lines) + "\n"


def run_metadata_command(detection: Detection, *, password: str | None = None) -> CommandOutput:
    """Handler for ``doreader metadata <file>`` (DOCX)."""

    del password  # OOXML encryption is rejected during detection; kept for CLI symmetry.
    opened = open_docx(detection)
    try:
        data = extract_docx_metadata(opened)
    finally:
        opened.close()
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    return CommandOutput(
        data=data,
        markdown=with_markdown_notices(
            render_docx_metadata_markdown(data), warnings=warnings
        ),
        source=detection.to_source(),
        warnings=warnings,
        next=[],
    )
