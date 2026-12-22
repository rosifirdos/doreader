"""DOCX embedded image extraction, dedupe, anchors, OCR and manifest (E6, FR-50..54/68)."""

from __future__ import annotations

import io
import json
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..pdf.common import with_markdown_notices
from ..result import CommandOutput, DoreaderError, UsageError
from ..util.hashing import sha256_bytes
from ..util.paths import default_out_dir, ensure_within, safe_join
from ..util.slug import slugify
from .body import split_sections
from .common import (
    A,
    OpenedDocx,
    V,
    is_element,
    local_name,
    open_docx,
    rattr,
    wattr,
    wtag,
)

MAX_IMAGE_BYTES = 50 * 1024 * 1024  # 50 MiB per extracted image
MAX_IMAGES = 500
IMAGES_META_FILENAME = "images.json"

CHART_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"
DIAGRAM_NS = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
OLE_NS = "urn:schemas-microsoft-com:office:office"
_CHART_TAG = f"{{{CHART_NS}}}chart"
_DIAGRAM_REL_IDS_TAG = f"{{{DIAGRAM_NS}}}relIds"

_IMAGE_TAGS = {f"{{{A}}}blip", f"{{{V}}}imagedata"}
_EXT_RE = re.compile(r"^[a-z0-9]{1,5}$")
_UNSUPPORTED_IMAGE_FORMATS = {"emf", "wmf", "emz", "wmz"}
_FORMAT_TO_EXT = {
    "jpeg": "jpeg",
    "jpg": "jpg",
    "png": "png",
    "gif": "gif",
    "bmp": "bmp",
    "tiff": "tiff",
    "tif": "tiff",
    "webp": "webp",
    "jp2": "jp2",
    "jpx": "jpx",
    "ppm": "ppm",
    "ico": "ico",
    "emf": "emf",
    "wmf": "wmf",
}
_CONTAINER_TAGS = {wtag("sdt"), wtag("sdtContent"), wtag("customXml")}
_SKIP_INLINE_TAGS = {
    wtag("pPr"),
    wtag("rPr"),
    wtag("bookmarkStart"),
    wtag("bookmarkEnd"),
    wtag("proofErr"),
    wtag("commentRangeStart"),
    wtag("commentRangeEnd"),
    wtag("commentReference"),
    wtag("footnoteReference"),
    wtag("endnoteReference"),
}


def image_filename(index: int, ext: str) -> str:
    safe_ext = str(ext or "").strip().lower().lstrip(".")
    if not _EXT_RE.match(safe_ext):
        safe_ext = "bin"
    return f"image-{index:03d}.{safe_ext}"


def _append_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def _iter_direct_items(container: Any) -> list[Any]:
    """Flatten sdt/customXml wrappers inside table/row/cell containers."""

    items: list[Any] = []
    for child in container:
        if not is_element(child):
            continue
        tag = child.tag
        if tag in (wtag("tbl"), wtag("tr"), wtag("tc"), wtag("p")):
            items.append(child)
        elif tag in _CONTAINER_TAGS:
            items.extend(_iter_direct_items(child))
    return items


def _cell_column_map(row: Any) -> list[tuple[Any, int]]:
    cells: list[tuple[Any, int]] = []
    col_cursor = 0
    for tc in (item for item in _iter_direct_items(row) if item.tag == wtag("tc")):
        col = col_cursor
        span = 1
        tc_pr = tc.find(wtag("tcPr"))
        if tc_pr is not None:
            grid_span = tc_pr.find(wtag("gridSpan"))
            if grid_span is not None:
                raw = wattr(grid_span, "val")
                try:
                    span = max(1, int(raw)) if raw is not None else 1
                except ValueError:
                    span = 1
        cells.append((tc, col))
        col_cursor += span
    return cells


def extract_drawing_alt(node: Any) -> str:
    """Return alt/descr text for a drawing-like XML node."""

    for candidate in node.iter():
        tag = getattr(candidate, "tag", "")
        if isinstance(tag, str) and local_name(tag) == "docPr":
            alt = (
                candidate.get("descr")
                or candidate.get("title")
                or candidate.get("name")
                or ""
            )
            if alt:
                return str(alt).strip()
    # VML fallback: v:shape@alt or v:imagedata@o:title.
    for candidate in node.iter():
        tag = getattr(candidate, "tag", "")
        if not isinstance(tag, str):
            continue
        if tag == f"{{{V}}}shape":
            alt = candidate.get("alt") or ""
            if alt:
                return str(alt).strip()
        if tag == f"{{{V}}}imagedata":
            alt = candidate.get(f"{{{OLE_NS}}}title") or ""
            if alt:
                return str(alt).strip()
    return ""


def drawing_kind(node: Any) -> str | None:
    """Classify a drawing/pict/object node: image, ole, chart, smartart or None."""

    tag = getattr(node, "tag", "")
    if tag == wtag("object"):
        return "ole"
    for element in node.iter():
        element_tag = getattr(element, "tag", "")
        if not isinstance(element_tag, str):
            continue
        if element_tag == f"{{{OLE_NS}}}OLEObject":
            return "ole"
        if element_tag == _CHART_TAG:
            return "chart"
        if element_tag == _DIAGRAM_REL_IDS_TAG:
            return "smartart"
        if local_name(element_tag) == "graphicData":
            uri = (element.get("uri") or "").lower()
            if "/ole" in uri:
                return "ole"
            if "/diagram" in uri:
                return "smartart"
            if uri.endswith("/chart"):
                return "chart"
    for element in node.iter():
        element_tag = getattr(element, "tag", "")
        if isinstance(element_tag, str) and element_tag in _IMAGE_TAGS:
            return "image"
    return None


def object_marker(kind: str, alt: str = "") -> str:
    """Human-readable inline marker for embedded objects (no extraction/execution)."""

    if kind == "ole":
        return "[Objek tertanam: OLE]"
    if kind == "chart":
        return f"[Diagram: {alt}]" if alt else "[Diagram]"
    if kind == "smartart":
        return f"[SmartArt: {alt}]" if alt else "[SmartArt]"
    return ""


def _image_relationship_refs(node: Any) -> list[tuple[str | None, bool]]:
    """Return ``(rId, is_linked)`` pairs for image references inside a node."""

    refs: list[tuple[str | None, bool]] = []
    for element in node.iter():
        tag = getattr(element, "tag", "")
        if not isinstance(tag, str):
            continue
        if tag == f"{{{A}}}blip":
            embed = rattr(element, "embed")
            link = rattr(element, "link")
            if embed:
                refs.append((embed, False))
            elif link:
                refs.append((link, True))
        elif tag == f"{{{V}}}imagedata":
            rid = rattr(element, "id")
            if rid:
                refs.append((rid, False))
    return refs


def _resolve_package_ext(part_name: str, data: bytes) -> tuple[str, int | None, int | None]:
    """Preserve the original media extension when safe; fall back to Pillow."""

    basename = str(part_name).replace("\\", "/").rsplit("/", 1)[-1]
    candidate = posixpath.splitext(basename)[1].lower().lstrip(".")
    pillow_fmt: str | None = None
    width: int | None = None
    height: int | None = None
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            pillow_fmt = (image.format or "").lower()
            width, height = image.size
            width = int(width)
            height = int(height)
    except Exception:  # noqa: BLE001 - unsupported/broken image: still keep bytes
        pillow_fmt = None
    if _EXT_RE.match(candidate):
        return candidate, width, height
    mapped = _FORMAT_TO_EXT.get(pillow_fmt or "")
    if mapped and _EXT_RE.match(mapped):
        return mapped, width, height
    if pillow_fmt and _EXT_RE.match(pillow_fmt):
        return pillow_fmt, width, height
    return "bin", width, height


def _markdown_escape_alt(alt: str, fallback: str) -> str:
    text = re.sub(r"\s+", " ", str(alt or "")).strip()
    if not text:
        text = fallback
    return text.replace("\\", "\\\\").replace("]", "\\]")


def _image_markdown(alt: str, file: str, index: int) -> str:
    label = _markdown_escape_alt(alt, f"Gambar {index}")
    return f"![{label}](images/{file})"


@dataclass
class DocxImageOccurrence:
    image_index: int
    file: str
    sha256: str
    anchor: dict[str, Any]
    alt: str
    duplicate: bool = False
    table_index: int | None = None

    def to_entry(self, *, path: str | None = None) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "image_index": self.image_index,
            "file": self.file,
            "sha256": self.sha256,
            "anchor": {
                "section": self.anchor.get("section"),
                "paragraph": self.anchor.get("paragraph"),
                "cell_path": [dict(item) for item in (self.anchor.get("cell_path") or [])],
            },
            "alt": self.alt or None,
            "duplicate": self.duplicate,
        }
        if path is not None:
            entry["path"] = path
        return entry


@dataclass
class DocxImage:
    index: int
    file: str
    ext: str
    data: bytes
    width: int
    height: int
    sha256: str
    alt: str
    anchor: dict[str, Any]
    source_part: str
    occurrences: list[DocxImageOccurrence] = field(default_factory=list)
    text: str | None = None
    ocr: dict[str, Any] | None = None

    @property
    def format(self) -> str:
        return self.ext

    @property
    def size_bytes(self) -> int:
        return len(self.data)


@dataclass
class DocxImagesResult:
    images: list[DocxImage]
    occurrences: list[DocxImageOccurrence]
    embedded_objects: list[dict[str, Any]]
    warnings: list[str]
    sections: int


class DocxImageCollector:
    """Collects image occurrences in document order with anchors and dedupe."""

    def __init__(
        self,
        opened: OpenedDocx,
        *,
        tracked_changes: str = "final",
        max_images: int = MAX_IMAGES,
        max_image_bytes: int = MAX_IMAGE_BYTES,
    ) -> None:
        self.opened = opened
        self.tracked_changes = tracked_changes
        self.max_images = max_images
        self.max_image_bytes = max_image_bytes
        self.images: list[DocxImage] = []
        self.occurrences: list[DocxImageOccurrence] = []
        self.embedded_objects: list[dict[str, Any]] = []
        self.warnings: list[str] = []
        self._by_sha: dict[str, DocxImage] = {}
        self._rels = opened.rels_for("word/document.xml")
        self._table_counter = 0
        self._table_markers: dict[int, list[str]] = {}

    # -- warnings / helpers ------------------------------------------------

    def add_warning(self, message: str) -> None:
        _append_unique(self.warnings, message)

    def _anchor_dict(
        self, section: int, anchor: int, cell_path: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            "section": section,
            "paragraph": anchor,
            "cell_path": [dict(item) for item in cell_path],
        }

    # -- image recording ---------------------------------------------------

    def _fallback_marker(self, alt: str) -> str:
        return f"[Gambar: {alt}]" if alt else "[Gambar]"

    def _record_image_ref(
        self,
        rid: str | None,
        *,
        linked: bool,
        alt: str,
        section: int,
        anchor: int,
        cell_path: list[dict[str, Any]],
        table_index: int | None,
    ) -> str:
        fallback = self._fallback_marker(alt)
        if not rid:
            self.add_warning("Gambar tertanam tidak memiliki relasi (r:embed/r:id); dilewati.")
            return fallback
        rel = self._rels.get(rid)
        if rel is None:
            self.add_warning(
                f"Gambar dengan relasi {rid} tidak ditemukan pada word/_rels/document.xml.rels; "
                "dilewati."
            )
            return fallback
        if linked or rel.get("external") == "true":
            self.add_warning(
                f"Gambar tertaut eksternal ({rid}) tidak diambil "
                "(NFR-01: tidak ada akses jaringan)."
            )
            return fallback
        target = str(rel.get("resolved") or "")
        if not target or not self.opened.has_part(target):
            self.add_warning(
                f"Media gambar '{target or rid}' tidak ditemukan di dalam paket DOCX; dilewati."
            )
            return fallback
        data = self.opened.read_part_bytes(target)
        if data is None:
            self.add_warning(
                f"Media gambar '{target}' tidak dapat dibaca atau melebihi batas ukuran "
                f"{self.max_image_bytes} byte; dilewati."
            )
            return fallback
        if len(data) > self.max_image_bytes:
            self.add_warning(
                f"Media gambar '{target}' berukuran {len(data)} byte melebihi batas "
                f"{self.max_image_bytes} byte; dilewati."
            )
            return fallback
        digest = sha256_bytes(data)
        anchor_dict = self._anchor_dict(section, anchor, cell_path)
        existing = self._by_sha.get(digest)
        if existing is not None:
            occurrence = DocxImageOccurrence(
                image_index=existing.index,
                file=existing.file,
                sha256=digest,
                anchor=anchor_dict,
                alt=alt,
                duplicate=True,
                table_index=table_index,
            )
            existing.occurrences.append(occurrence)
            self.occurrences.append(occurrence)
            return _image_markdown(alt, existing.file, existing.index)
        if len(self.images) >= self.max_images:
            self.add_warning(
                f"Batas {self.max_images} gambar unik tercapai; gambar berikutnya dilewati."
            )
            return fallback
        ext, width, height = _resolve_package_ext(target, data)
        index = len(self.images) + 1
        filename = image_filename(index, ext)
        image = DocxImage(
            index=index,
            file=filename,
            ext=ext,
            data=data,
            width=width or 0,
            height=height or 0,
            sha256=digest,
            alt=alt,
            anchor=anchor_dict,
            source_part=target,
        )
        occurrence = DocxImageOccurrence(
            image_index=index,
            file=filename,
            sha256=digest,
            anchor=anchor_dict,
            alt=alt,
            duplicate=False,
            table_index=table_index,
        )
        image.occurrences.append(occurrence)
        self._by_sha[digest] = image
        self.images.append(image)
        self.occurrences.append(occurrence)
        if ext in _UNSUPPORTED_IMAGE_FORMATS:
            self.add_warning(
                f"Gambar {index} ({filename}) memakai format {ext.upper()} yang tidak didukung "
                "untuk pratinjau/OCR; file asli tetap diekstrak."
            )
        elif width is None or height is None:
            self.add_warning(
                f"Gambar {index} ({filename}) tidak dapat dibaca Pillow; dimensi tidak diketahui."
            )
        return _image_markdown(alt, filename, index)

    def record_drawing(
        self,
        node: Any,
        *,
        section: int,
        anchor: int,
        cell_path: list[dict[str, Any]] | None = None,
        table_index: int | None = None,
        scan_textboxes: bool = True,
    ) -> str:
        """Record a drawing/pict/object node and return its inline marker."""

        path = list(cell_path or [])
        alt = extract_drawing_alt(node)
        kind = drawing_kind(node)
        anchor_dict = self._anchor_dict(section, anchor, path)
        marker = ""
        if kind in ("ole", "chart", "smartart"):
            entry: dict[str, Any] = {
                "type": kind,
                "anchor": anchor_dict,
                "name": alt or None,
                "alt": alt or None,
            }
            if kind == "ole":
                prog_id = ""
                for element in node.iter():
                    tag = getattr(element, "tag", "")
                    if isinstance(tag, str) and tag == f"{{{OLE_NS}}}OLEObject":
                        prog_id = element.get("ProgID") or element.get("ProgId") or ""
                        rel_id = rattr(element, "id")
                        if rel_id and rel_id in self._rels:
                            entry["part"] = self._rels[rel_id].get("resolved")
                        break
                if prog_id:
                    entry["prog_id"] = prog_id
            self.embedded_objects.append(entry)
            marker = object_marker(kind, alt)
        elif kind == "image":
            parts: list[str] = []
            for rid, linked in _image_relationship_refs(node):
                parts.append(
                    self._record_image_ref(
                        rid,
                        linked=linked,
                        alt=alt,
                        section=section,
                        anchor=anchor,
                        cell_path=path,
                        table_index=table_index,
                    )
                )
            marker = " ".join(part for part in parts if part)
        if marker and table_index is not None:
            self._table_markers.setdefault(table_index, []).append(marker)
        if scan_textboxes:
            for txbx in node.iter(wtag("txbxContent")):
                self._scan_textbox(
                    txbx,
                    section=section,
                    anchor=anchor,
                    cell_path=path,
                    table_index=table_index,
                )
        return marker

    def markers_for_table(self, table_index: int) -> list[str]:
        return list(self._table_markers.get(table_index, []))

    # -- standalone traversal ---------------------------------------------

    def _scan_textbox(
        self,
        txbx: Any,
        *,
        section: int,
        anchor: int,
        cell_path: list[dict[str, Any]],
        table_index: int | None,
    ) -> None:
        for child in txbx:
            if not is_element(child):
                continue
            if child.tag == wtag("p"):
                self.scan_paragraph(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )
            elif child.tag == wtag("tbl"):
                self.record_table(
                    child,
                    section=section,
                    paragraph=anchor,
                    cell_path_prefix=cell_path,
                )
            elif child.tag in _CONTAINER_TAGS:
                self._scan_textbox(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )

    def _walk_run(
        self,
        run: Any,
        *,
        section: int,
        anchor: int,
        cell_path: list[dict[str, Any]],
        table_index: int | None,
    ) -> None:
        for child in run:
            if not is_element(child):
                continue
            tag = child.tag
            if tag == wtag("rPr"):
                continue
            if tag in (wtag("drawing"), wtag("pict"), wtag("object")):
                self.record_drawing(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                    scan_textboxes=True,
                )
            elif tag == wtag("txbxContent"):
                self._scan_textbox(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )

    def _walk_inline(
        self,
        parent: Any,
        *,
        section: int,
        anchor: int,
        cell_path: list[dict[str, Any]],
        table_index: int | None,
    ) -> None:
        for child in parent:
            if not is_element(child):
                continue
            tag = child.tag
            if tag in _SKIP_INLINE_TAGS:
                continue
            if tag == wtag("r"):
                self._walk_run(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )
            elif tag in (wtag("hyperlink"), wtag("smartTag"), wtag("fldSimple")):
                self._walk_inline(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )
            elif tag in (wtag("ins"), wtag("moveTo")):
                self._walk_inline(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )
            elif tag in (wtag("del"), wtag("moveFrom")):
                if self.tracked_changes == "all":
                    self._walk_inline(
                        child,
                        section=section,
                        anchor=anchor,
                        cell_path=cell_path,
                        table_index=table_index,
                    )
            elif tag == wtag("txbxContent"):
                self._scan_textbox(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )
            elif tag in (wtag("sdt"), wtag("sdtContent"), wtag("customXml")):
                self._walk_inline(
                    child,
                    section=section,
                    anchor=anchor,
                    cell_path=cell_path,
                    table_index=table_index,
                )

    def scan_paragraph(
        self,
        paragraph: Any,
        *,
        section: int,
        anchor: int,
        cell_path: list[dict[str, Any]],
        table_index: int | None,
    ) -> None:
        self._walk_inline(
            paragraph,
            section=section,
            anchor=anchor,
            cell_path=cell_path,
            table_index=table_index,
        )

    def record_table(
        self,
        tbl: Any,
        *,
        section: int,
        paragraph: int,
        cell_path_prefix: list[dict[str, Any]] | None = None,
    ) -> None:
        """Walk a table (and nested tables) collecting images with cell anchors."""

        self._table_counter += 1
        table_index = self._table_counter
        prefix = list(cell_path_prefix or [])
        rows = [item for item in _iter_direct_items(tbl) if item.tag == wtag("tr")]
        for row_index, row in enumerate(rows):
            for tc, col_index in _cell_column_map(row):
                cell_path = prefix + [
                    {"table": table_index, "row": row_index, "col": col_index}
                ]
                for item in _iter_direct_items(tc):
                    if item.tag == wtag("p"):
                        self.scan_paragraph(
                            item,
                            section=section,
                            anchor=paragraph,
                            cell_path=cell_path,
                            table_index=table_index,
                        )
                    elif item.tag == wtag("tbl"):
                        self.record_table(
                            item,
                            section=section,
                            paragraph=paragraph,
                            cell_path_prefix=cell_path,
                        )

    def collect_document(self) -> DocxImagesResult:
        sections = split_sections(self.opened.document_root())
        body_paragraphs = 0
        for section in sections:
            for block in section.blocks:
                if block.tag == wtag("p"):
                    body_paragraphs += 1
                    self.scan_paragraph(
                        block,
                        section=section.index,
                        anchor=body_paragraphs,
                        cell_path=[],
                        table_index=None,
                    )
                elif block.tag == wtag("tbl"):
                    self.record_table(
                        block,
                        section=section.index,
                        paragraph=body_paragraphs,
                    )
        return DocxImagesResult(
            images=list(self.images),
            occurrences=list(self.occurrences),
            embedded_objects=list(self.embedded_objects),
            warnings=list(self.warnings),
            sections=len(sections),
        )


def extract_docx_images(
    opened: OpenedDocx, *, tracked_changes: str = "final"
) -> DocxImagesResult:
    """Extract embedded images from an opened DOCX in document order."""

    collector = DocxImageCollector(opened, tracked_changes=tracked_changes)
    return collector.collect_document()


# ---------------------------------------------------------------------------
# OCR (optional, FR-53)
# ---------------------------------------------------------------------------


def apply_ocr_to_images(
    images: list[DocxImage],
    *,
    lang: str,
    warnings: list[str],
) -> dict[str, Any]:
    """Run the configured OCR backend on extracted images; never fatal without backend."""

    from ..ocr.base import OCR_INSTALL_COMMAND
    from ..ocr.service import recognize_image, select_backend, validate_languages

    info: dict[str, Any] = {
        "enabled": True,
        "available": False,
        "backend": None,
        "lang": lang,
        "languages": [],
    }
    backend = select_backend()
    if backend is None:
        _append_unique(
            warnings,
            "--ocr-images: backend OCR tidak tersedia; gambar diekstrak tanpa OCR. "
            f"Pasang dengan '{OCR_INSTALL_COMMAND}'.",
        )
        return info
    codes, normalized = validate_languages(backend, lang)
    info.update(
        {
            "available": True,
            "backend": backend.name,
            "lang": normalized,
            "languages": codes,
        }
    )
    from PIL import Image

    for image in images:
        if image.ext in _UNSUPPORTED_IMAGE_FORMATS:
            continue
        try:
            with Image.open(io.BytesIO(image.data)) as pil_image:
                result = recognize_image(backend, pil_image, normalized)
        except DoreaderError as exc:
            _append_unique(
                warnings,
                f"OCR gambar {image.index} ({image.file}) gagal: {exc.message}",
            )
            continue
        except Exception as exc:  # noqa: BLE001 - optional OCR must not fail extraction
            _append_unique(
                warnings,
                f"OCR gambar {image.index} ({image.file}) gagal: {type(exc).__name__}: {exc}",
            )
            continue
        text_value = str(result.get("text") or "")
        confidence = float(result.get("confidence") or 0.0)
        image.text = text_value
        image.ocr = {
            "text": text_value,
            "confidence": confidence,
            "backend": backend.name,
            "lang": normalized,
        }
    return info


# ---------------------------------------------------------------------------
# Writer / manifest
# ---------------------------------------------------------------------------


@dataclass
class WrittenDocxImages:
    images_dir: Path
    images_json: Path | None
    entries: list[dict[str, Any]]
    occurrence_entries: list[dict[str, Any]]
    image_paths: list[Path]
    embedded_objects: list[dict[str, Any]]
    ocr_info: dict[str, Any] | None = None


def build_docx_image_entries(
    images: list[DocxImage], images_dir: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[Path]]:
    """Build manifest entries (without writing files)."""

    target = Path(images_dir).resolve()
    entries: list[dict[str, Any]] = []
    paths: list[Path] = []
    occurrence_entries: list[dict[str, Any]] = []
    for image in images:
        filename = image_filename(image.index, image.ext)
        safe_ext = filename.rsplit(".", 1)[-1]
        image_path = ensure_within(target, target / filename)
        paths.append(image_path)
        occurrence_list: list[dict[str, Any]] = []
        for occurrence in image.occurrences:
            occurrence_entry = occurrence.to_entry(path=str(image_path))
            occurrence_entry["text"] = image.text
            occurrence_list.append(occurrence_entry)
            occurrence_entries.append(occurrence_entry)
        entry: dict[str, Any] = {
            "index": image.index,
            "file": filename,
            "format": safe_ext,
            "width": image.width,
            "height": image.height,
            "size_bytes": image.size_bytes,
            "sha256": image.sha256,
            "anchor": {
                "section": image.anchor.get("section"),
                "paragraph": image.anchor.get("paragraph"),
                "cell_path": [
                    dict(item) for item in (image.anchor.get("cell_path") or [])
                ],
            },
            "alt": image.alt or None,
            "path": str(image_path),
            "occurrences": occurrence_list,
            "text": image.text,
            "ocr": dict(image.ocr) if image.ocr is not None else None,
        }
        entries.append(entry)
    return entries, occurrence_entries, paths


def write_docx_images(
    images_dir: str | Path,
    result: DocxImagesResult,
    *,
    sections: int,
    ocr_info: dict[str, Any] | None = None,
) -> WrittenDocxImages:
    """Write unique images and ``images.json`` (skips creating dir when no images)."""

    target = Path(images_dir).resolve()
    entries, occurrence_entries, paths = build_docx_image_entries(result.images, target)
    if not result.images:
        return WrittenDocxImages(
            images_dir=target,
            images_json=None,
            entries=[],
            occurrence_entries=[],
            image_paths=[],
            embedded_objects=[
                {
                    "type": item.get("type"),
                    "anchor": item.get("anchor"),
                    "name": item.get("name"),
                    "alt": item.get("alt"),
                    **(
                        {"prog_id": item["prog_id"]}
                        if item.get("prog_id") is not None
                        else {}
                    ),
                    **({"part": item["part"]} if item.get("part") is not None else {}),
                }
                for item in result.embedded_objects
            ],
            ocr_info=ocr_info,
        )

    target.mkdir(parents=True, exist_ok=True)
    for stale in target.glob("image-*"):
        if stale.is_file():
            stale.unlink()
    images_json = target / IMAGES_META_FILENAME
    if images_json.exists():
        images_json.unlink()

    for image, image_path in zip(result.images, paths, strict=True):
        ensure_within(target, image_path)
        image_path.write_bytes(image.data)

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "format": "docx",
        "sections": sections,
        "count": len(entries),
        "occurrence_count": len(occurrence_entries),
        "images": entries,
        "occurrences": occurrence_entries,
        "embedded_objects": [
            {
                "type": item.get("type"),
                "anchor": item.get("anchor"),
                "name": item.get("name"),
                "alt": item.get("alt"),
                **({"prog_id": item["prog_id"]} if item.get("prog_id") is not None else {}),
                **({"part": item["part"]} if item.get("part") is not None else {}),
            }
            for item in result.embedded_objects
        ],
    }
    if ocr_info is not None:
        payload["ocr"] = ocr_info
    images_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return WrittenDocxImages(
        images_dir=target,
        images_json=images_json,
        entries=entries,
        occurrence_entries=occurrence_entries,
        image_paths=paths,
        embedded_objects=payload["embedded_objects"],
        ocr_info=ocr_info,
    )


def render_docx_images_markdown(
    data: dict[str, Any], *, out_dir: str
) -> str:
    images = data.get("images") or []
    if not images:
        return "doreader images\nTidak ada gambar tertanam pada dokumen DOCX ini.\n"
    lines = [f"doreader images - {len(images)} gambar unik (DOCX)"]
    for item in images:
        anchor = item.get("anchor") or {}
        section = anchor.get("section")
        paragraph = anchor.get("paragraph")
        cell_path = anchor.get("cell_path") or []
        location = f"bagian {section}, paragraf {paragraph}"
        if cell_path:
            last = cell_path[-1]
            location += f", tabel {last.get('table')} sel {last.get('row')},{last.get('col')}"
        alt = item.get("alt") or "-"
        lines.append(
            f"- Gambar {item['index']}: {location} | {item['format']} "
            f"{item['width']}x{item['height']} | {item['size_bytes']} byte | alt: {alt} | "
            f"{item['path']}"
        )
    occurrences = data.get("occurrence_count")
    if occurrences is not None:
        lines.append(f"Kemunculan: {occurrences} (duplikat menunjuk file yang sama)")
    images_json = data.get("images_json")
    if images_json:
        lines.append(f"Manifest: {images_json}")
    return "\n".join(lines) + "\n"


def default_images_dir(detection: Detection) -> Path:
    return default_out_dir(slugify(detection.path.stem)) / "images"


def run_images_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    out_dir: str | None,
    ocr_images: bool,
    password: str | None = None,
    lang: str = "id+en",
) -> CommandOutput:
    """Handler for ``doreader images <file>`` (DOCX)."""

    del password  # encrypted Office containers are rejected during detection
    if pages_spec:
        raise UsageError(
            "Opsi --pages hanya berlaku untuk PDF; DOCX tidak memiliki nomor halaman tetap.",
            hint="Hapus --pages dan jalankan ulang.",
            next=["doreader images --help"],
        )
    opened = open_docx(detection)
    try:
        result = extract_docx_images(opened)
    finally:
        opened.close()

    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    for warning in result.warnings:
        _append_unique(warnings, warning)
    next_steps: list[str] = []
    ocr_info: dict[str, Any] | None = None
    if ocr_images:
        ocr_info = apply_ocr_to_images(result.images, lang=lang, warnings=warnings)
        if not ocr_info.get("available"):
            _append_unique(next_steps, "pip install -r requirements-ocr.txt")

    bundle_root = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )
    images_dir = ensure_within(bundle_root, safe_join(bundle_root, "images"))
    written = write_docx_images(
        images_dir,
        result,
        sections=result.sections,
        ocr_info=ocr_info,
    )
    images_data = written.entries
    data: dict[str, Any] = {
        "format": "docx",
        "sections": result.sections,
        "count": len(images_data),
        "occurrence_count": len(written.occurrence_entries),
        "out_dir": str(written.images_dir),
        "images_json": str(written.images_json) if written.images_json else None,
        "images": images_data,
        "occurrences": written.occurrence_entries,
        "embedded_objects": written.embedded_objects,
        "ocr": written.ocr_info,
    }
    markdown = render_docx_images_markdown(data, out_dir=str(written.images_dir))
    return CommandOutput(
        data=data,
        markdown=with_markdown_notices(markdown, warnings=warnings, next_steps=next_steps),
        source=detection.to_source(),
        warnings=warnings,
        next=next_steps,
    )
