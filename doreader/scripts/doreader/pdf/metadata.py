"""PDF metadata extraction (core + PDF info dictionary + XMP when present)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ..detect import Detection
from ..result import CommandOutput
from .common import (
    clean_metadata_value,
    corrupt_pdf_error,
    ensure_pdf_document,
    open_pdf,
    pdf_version,
    require_pymupdf,
    with_markdown_notices,
)

# Known paper sizes in PostScript points (portrait order: short side, long side).
_PAGE_FORMATS: tuple[tuple[float, float, str], ...] = (
    (419.53, 595.28, "A5"),
    (595.28, 841.89, "A4"),
    (841.89, 1190.55, "A3"),
    (612.0, 792.0, "Letter"),
    (612.0, 1008.0, "Legal"),
)
_PAGE_FORMAT_TOLERANCE_PT = 4.0

_PDF_DATE_RE = re.compile(
    r"^(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?"
    r"(?:(Z)|([+-])(\d{2})'?(\d{2})?'?)?$"
)


def parse_pdf_date(value: str | None) -> str | None:
    """Convert a PDF date string (``D:YYYYMMDDHHmmSS+HH'mm'``) to ISO 8601."""

    if not value:
        return None
    from datetime import datetime, timedelta, timezone

    text = value.strip()
    if text.startswith("D:"):
        text = text[2:]
    # Some producers append garbage/whitespace; only inspect the leading timestamp.
    text = text.strip()
    match = _PDF_DATE_RE.match(text)
    if not match:
        return None
    year = int(match.group(1))
    month = int(match.group(2) or 1)
    day = int(match.group(3) or 1)
    hour = int(match.group(4) or 0)
    minute = int(match.group(5) or 0)
    second = int(match.group(6) or 0)
    tz: timezone | timedelta | None = None
    if match.group(7):
        tz = timezone.utc
    elif match.group(8):
        sign = 1 if match.group(8) == "+" else -1
        tz_hours = int(match.group(9))
        tz_minutes = int(match.group(10) or 0)
        tz = timezone(sign * timedelta(hours=tz_hours, minutes=tz_minutes))
    try:
        stamp = datetime(year, month, day, hour, minute, second, tzinfo=tz)
    except ValueError:
        return None
    return stamp.isoformat(timespec="seconds")


def page_format_label(width_pt: float, height_pt: float) -> str | None:
    """Return a paper-size label such as ``"A4"`` when dimensions are close."""

    short_side, long_side = sorted((width_pt, height_pt))
    for candidate_short, candidate_long, label in _PAGE_FORMATS:
        if (
            abs(short_side - candidate_short) <= _PAGE_FORMAT_TOLERANCE_PT
            and abs(long_side - candidate_long) <= _PAGE_FORMAT_TOLERANCE_PT
        ):
            return label
    return None


def page_size_dict(width_pt: float, height_pt: float) -> dict[str, Any]:
    """Serialise page dimensions in points and millimetres."""

    return {
        "width_pt": round(float(width_pt), 2),
        "height_pt": round(float(height_pt), 2),
        "width_mm": round(float(width_pt) / 72.0 * 25.4, 1),
        "height_mm": round(float(height_pt) / 72.0 * 25.4, 1),
        "label": page_format_label(width_pt, height_pt),
        "orientation": "portrait" if float(height_pt) >= float(width_pt) else "landscape",
    }


_XMP_FIELD_NAMES: dict[str, str] = {
    "title": "title",
    "creator": "author",
    "description": "subject",
    "subject": "keywords",
    "Keywords": "keywords",
    "CreatorTool": "creator_tool",
    "CreateDate": "create_date",
    "ModifyDate": "modify_date",
}


def extract_xmp_fields(xmp: str | None) -> dict[str, Any]:
    """Best-effort extraction of common Dublin Core / XMP fields from raw XMP XML.

    Only local element names are matched (namespace prefixes vary between
    producers). Malformed XMP never raises; the raw ``xmp`` string remains the
    authoritative payload.
    """

    if not xmp or not xmp.strip():
        return {}
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xmp.strip())
    except ET.ParseError:
        return {}
    fields: dict[str, Any] = {}
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        local_name = element.tag.rsplit("}", 1)[-1]
        key = _XMP_FIELD_NAMES.get(local_name)
        if key is None or key in fields:
            continue
        # Dublin Core fields wrap their value in rdf:Alt/Seq/Bag/list items.
        text = " ".join(part.strip() for part in element.itertext() if part.strip())
        if text:
            fields[key] = text
    return fields


@dataclass
class PdfMetadata:
    data: dict[str, Any]
    repaired: bool
    warnings: list[str]


def extract_metadata(detection: Detection, *, password: str | None) -> PdfMetadata:
    """Extract PDF metadata from an opened document."""

    require_pymupdf()
    opened = open_pdf(detection, command="metadata", password=password)
    try:
        ensure_pdf_document(opened, command="metadata")
        doc = opened.doc
        try:
            page_count = int(doc.page_count)
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        info = doc.metadata or {}
        version = pdf_version(doc, detection)

        page_sizes: list[dict[str, Any]] = []
        first_page_size: dict[str, Any] | None = None
        try:
            for index in range(page_count):
                rect = doc[index].rect
                width_pt, height_pt = float(rect.width), float(rect.height)
                size = page_size_dict(width_pt, height_pt)
                if first_page_size is None:
                    first_page_size = size
                key = (size["width_pt"], size["height_pt"])
                for entry in page_sizes:
                    if (entry["width_pt"], entry["height_pt"]) == key:
                        entry["count"] += 1
                        break
                else:
                    page_sizes.append(
                        {
                            "width_pt": size["width_pt"],
                            "height_pt": size["height_pt"],
                            "width_mm": size["width_mm"],
                            "height_mm": size["height_mm"],
                            "label": size["label"],
                            "orientation": size["orientation"],
                            "count": 1,
                        }
                    )
        except Exception:  # noqa: BLE001 - metadata remains useful even if a page rect fails
            pass

        xmp: str | None = None
        try:
            raw_xmp = doc.get_xml_metadata()
            if raw_xmp and raw_xmp.strip():
                xmp = raw_xmp
        except Exception:  # noqa: BLE001
            xmp = None
        xmp_fields = extract_xmp_fields(xmp)

        creation_date = clean_metadata_value(info.get("creationDate"))
        mod_date = clean_metadata_value(info.get("modDate"))
        data: dict[str, Any] = {
            "format": "pdf",
            "pdf_version": version,
            "pages": page_count,
            "encrypted": opened.encrypted,
            "title": clean_metadata_value(info.get("title")) or xmp_fields.get("title"),
            "author": clean_metadata_value(info.get("author")) or xmp_fields.get("author"),
            "subject": clean_metadata_value(info.get("subject")) or xmp_fields.get("subject"),
            "keywords": clean_metadata_value(info.get("keywords")) or xmp_fields.get("keywords"),
            "creator": clean_metadata_value(info.get("creator")),
            "producer": clean_metadata_value(info.get("producer")),
            "creation_date": creation_date,
            "mod_date": mod_date,
            "created": parse_pdf_date(creation_date),
            "modified": parse_pdf_date(mod_date),
            "trapped": clean_metadata_value(info.get("trapped")),
            "page_size": first_page_size,
            "page_sizes": page_sizes,
            "xmp": xmp,
            "xmp_fields": xmp_fields,
        }
        warnings: list[str] = []
        if opened.repaired:
            warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
        return PdfMetadata(data=data, repaired=opened.repaired, warnings=warnings)
    finally:
        opened.close()


def _display(value: Any) -> str:
    return "-" if value is None or value == "" else str(value)


def render_metadata_markdown(data: dict[str, Any]) -> str:
    lines = ["doreader metadata", f"Format        : PDF ({_display(data.get('pdf_version'))})"]
    lines.append(f"Halaman       : {data.get('pages')}")
    lines.append(f"Terenkripsi   : {'ya' if data.get('encrypted') else 'tidak'}")
    page_size = data.get("page_size")
    if page_size:
        label = f", {page_size['label']}" if page_size.get("label") else ""
        lines.append(
            f"Ukuran halaman: {page_size['width_pt']} x {page_size['height_pt']} pt "
            f"({page_size['orientation']}{label})"
        )
    else:
        lines.append("Ukuran halaman: -")
    for label, key in (
        ("Judul", "title"),
        ("Penulis", "author"),
        ("Subjek", "subject"),
        ("Kata kunci", "keywords"),
        ("Pembuat", "creator"),
        ("Produser", "producer"),
        ("Dibuat", "created"),
        ("Dimodifikasi", "modified"),
    ):
        lines.append(f"{label:<14}: {_display(data.get(key))}")
    xmp = data.get("xmp")
    xmp_note = f"ada ({len(xmp)} karakter)" if xmp else "tidak ada"
    lines.append(f"XMP           : {xmp_note}")
    return "\n".join(lines) + "\n"


def run_metadata_command(detection: Detection, *, password: str | None) -> CommandOutput:
    """Handler for ``doreader metadata <file>`` (PDF)."""

    result = extract_metadata(detection, password=password)
    warnings = list(result.warnings)
    if not detection.extension_ok:
        warnings.insert(
            0,
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format}).",
        )
    return CommandOutput(
        data=result.data,
        markdown=with_markdown_notices(render_metadata_markdown(result.data), warnings=warnings),
        source=detection.to_source(),
        warnings=warnings,
        next=[],
    )
