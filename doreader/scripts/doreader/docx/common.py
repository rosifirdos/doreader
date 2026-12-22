"""Shared DOCX package opening, OOXML validation, styles and numbering helpers."""

from __future__ import annotations

import posixpath
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..result import (
    MissingDependencyError,
    UnsupportedInputError,
)

try:  # lxml is a transitive dependency of python-docx; keep import failures structured.
    from lxml import etree  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - only when python-docx/lxml are missing
    etree = None  # type: ignore[assignment]

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
V = "urn:schemas-microsoft-com:vml"
CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC = "http://purl.org/dc/elements/1.1/"
DCTERMS = "http://purl.org/dc/terms/"
VT = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"

# Safety cap for reading a single XML part from the OOXML package.
MAX_XML_PART_BYTES = 50 * 1024 * 1024
PYTHON_DOCX_HINT = "Jalankan: pip install -r requirements.txt"

_DOCX_MODULE: Any | None = None
_DOCX_LOADED = False
_DOCX_LOCK = threading.Lock()


def _load_docx() -> Any | None:
    """Import python-docx lazily, serialised for parallel batch workers."""

    global _DOCX_MODULE, _DOCX_LOADED
    if _DOCX_LOADED:
        return _DOCX_MODULE
    with _DOCX_LOCK:
        if not _DOCX_LOADED:
            try:
                import docx  # type: ignore[import-not-found]

                _DOCX_MODULE = docx
            except ImportError:
                _DOCX_MODULE = None
            _DOCX_LOADED = True
    return _DOCX_MODULE


def require_docx() -> Any:
    """Import python-docx lazily or raise a structured exit-code-5 error."""

    docx_module = _load_docx()
    if docx_module is None:
        raise MissingDependencyError(
            "Pustaka python-docx belum terpasang; perintah DOCX tidak dapat dijalankan.",
            hint=PYTHON_DOCX_HINT,
            next=[PYTHON_DOCX_HINT, "doreader doctor"],
            details={"package": "python-docx"},
        )
    if etree is None:  # pragma: no cover - lxml normally comes with python-docx
        raise MissingDependencyError(
            "Pustaka lxml belum terpasang; perintah DOCX tidak dapat dijalankan.",
            hint=PYTHON_DOCX_HINT,
            next=[PYTHON_DOCX_HINT, "doreader doctor"],
            details={"package": "lxml"},
        )
    return docx_module


def wtag(local: str) -> str:
    """Return a fully qualified WordprocessingML tag name."""

    return f"{{{W}}}{local}"


def wattr(element: Any, local: str, default: str | None = None) -> str | None:
    return element.get(wtag(local), default)


def rattr(element: Any, local: str, default: str | None = None) -> str | None:
    return element.get(f"{{{R}}}{local}", default)


def is_element(node: Any) -> bool:
    """Return True when an lxml node is an element (not a comment/PI)."""

    return isinstance(getattr(node, "tag", None), str)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def corrupt_docx_error(detection: Detection, *, reason: str = "corrupt") -> UnsupportedInputError:
    """Canonical exit-code-3 error for a DOCX that cannot be opened or parsed."""

    return UnsupportedInputError(
        f"DOCX rusak atau tidak dapat dibaca: {detection.path.name}",
        hint=(
            "Minta salinan file .docx yang utuh, atau simpan ulang dokumen dari Word/LibreOffice "
            "sebagai .docx."
        ),
        next=[
            "doreader doctor",
            f'doreader inspect "{detection.path}" --format json',
        ],
        details={"format": "docx", "path": str(detection.path), "reason": reason},
        source=detection.to_source(),
    )


def not_docx_error(
    detection: Detection, *, reason: str = "invalid-package"
) -> UnsupportedInputError:
    """Exit-code-3 error for a package that is not a valid Word DOCX document."""

    return UnsupportedInputError(
        f"File bukan DOCX yang valid (word/document.xml tidak sesuai): {detection.path.name}",
        hint=(
            "Pastikan file adalah dokumen Word .docx asli. File OOXML lain (xlsx/pptx) atau "
            "arsip ZIP biasa tidak didukung."
        ),
        next=["doreader doctor"],
        details={"format": "docx", "path": str(detection.path), "reason": reason},
        source=detection.to_source(),
    )


@dataclass
class StyleInfo:
    style_id: str
    name: str | None = None
    based_on: str | None = None
    outline_level: int | None = None
    num_id: str | None = None
    ilvl: int | None = None
    style_type: str | None = None


@dataclass
class Styles:
    """Parsed `word/styles.xml` map with basedOn inheritance helpers."""

    styles: dict[str, StyleInfo] = field(default_factory=dict)

    def get(self, style_id: str | None) -> StyleInfo | None:
        if not style_id:
            return None
        return self.styles.get(style_id)

    def name(self, style_id: str | None) -> str | None:
        info = self.get(style_id)
        return info.name if info else None

    def outline_level(self, style_id: str | None) -> int | None:
        seen: set[str] = set()
        current = style_id
        while current and current not in seen:
            seen.add(current)
            info = self.get(current)
            if info is None:
                return None
            if info.outline_level is not None:
                return info.outline_level
            current = info.based_on
        return None

    def num_pr(self, style_id: str | None) -> tuple[str | None, int | None]:
        seen: set[str] = set()
        current = style_id
        while current and current not in seen:
            seen.add(current)
            info = self.get(current)
            if info is None:
                return None, None
            if info.num_id is not None:
                return info.num_id, info.ilvl
            current = info.based_on
        return None, None


@dataclass(frozen=True)
class NumberingLevel:
    num_fmt: str = "decimal"
    lvl_text: str = "%1."
    start: int = 1


@dataclass
class Numbering:
    """Parsed `word/numbering.xml`: numId -> abstractNumId -> levels."""

    num_to_abstract: dict[str, str] = field(default_factory=dict)
    abstracts: dict[str, dict[int, NumberingLevel]] = field(default_factory=dict)

    def level(self, num_id: str | None, ilvl: int) -> NumberingLevel | None:
        if not num_id:
            return None
        abstract_id = self.num_to_abstract.get(num_id)
        if abstract_id is None:
            return None
        levels = self.abstracts.get(abstract_id, {})
        return levels.get(ilvl) or levels.get(0)


def _child_val(element: Any, local: str) -> str | None:
    child = element.find(wtag(local))
    if child is None:
        return None
    return wattr(child, "val")


def parse_styles(root: Any | None) -> Styles:
    styles = Styles()
    if root is None:
        return styles
    for node in root.findall(wtag("style")):
        style_id = wattr(node, "styleId")
        if not style_id:
            continue
        info = StyleInfo(style_id=style_id, style_type=wattr(node, "type"))
        name = node.find(wtag("name"))
        if name is not None:
            info.name = wattr(name, "val")
        based = node.find(wtag("basedOn"))
        if based is not None:
            info.based_on = wattr(based, "val")
        ppr = node.find(wtag("pPr"))
        if ppr is not None:
            outline = ppr.find(wtag("outlineLvl"))
            if outline is not None:
                raw = wattr(outline, "val")
                try:
                    info.outline_level = int(raw) if raw is not None else None
                except ValueError:
                    info.outline_level = None
            numpr = ppr.find(wtag("numPr"))
            if numpr is not None:
                num_id = _child_val(numpr, "numId")
                ilvl_raw = _child_val(numpr, "ilvl")
                info.num_id = num_id
                if ilvl_raw is not None:
                    try:
                        info.ilvl = int(ilvl_raw)
                    except ValueError:
                        info.ilvl = None
        styles.styles[style_id] = info
    return styles


def parse_numbering(root: Any | None) -> Numbering:
    numbering = Numbering()
    if root is None:
        return numbering
    for abstract in root.findall(wtag("abstractNum")):
        abstract_id = wattr(abstract, "abstractNumId")
        if abstract_id is None:
            continue
        levels: dict[int, NumberingLevel] = {}
        for lvl in abstract.findall(wtag("lvl")):
            ilvl_raw = wattr(lvl, "ilvl")
            try:
                ilvl = int(ilvl_raw) if ilvl_raw is not None else 0
            except ValueError:
                ilvl = 0
            num_fmt = _child_val(lvl, "numFmt") or "decimal"
            lvl_text_el = lvl.find(wtag("lvlText"))
            lvl_text = (wattr(lvl_text_el, "val") if lvl_text_el is not None else None) or "%1."
            start_raw = _child_val(lvl, "start")
            try:
                start = int(start_raw) if start_raw is not None else 1
            except ValueError:
                start = 1
            levels[ilvl] = NumberingLevel(num_fmt=num_fmt, lvl_text=lvl_text, start=start)
        numbering.abstracts[abstract_id] = levels
    for num in root.findall(wtag("num")):
        num_id = wattr(num, "numId")
        abstract_id = _child_val(num, "abstractNumId")
        if num_id is not None and abstract_id is not None:
            numbering.num_to_abstract[num_id] = abstract_id
    return numbering


def parse_settings(root: Any | None) -> dict[str, bool]:
    if root is None:
        return {"even_and_odd_headers": False, "track_revisions": False}
    return {
        "even_and_odd_headers": root.find(wtag("evenAndOddHeaders")) is not None,
        "track_revisions": root.find(wtag("trackRevisions")) is not None,
    }


def rels_path_for(part_name: str) -> str:
    """Return the OPC `.rels` part path for a given package part."""

    directory, filename = posixpath.split(part_name)
    return posixpath.join(directory, "_rels", f"{filename}.rels")


class OpenedDocx:
    """An open DOCX with python-docx's document tree plus raw OPC part access."""

    def __init__(
        self,
        *,
        detection: Detection,
        document: Any,
        archive: zipfile.ZipFile,
        member_names: set[str],
    ) -> None:
        self.detection = detection
        self.document = document
        self._archive = archive
        self._member_names = member_names
        self._xml_cache: dict[str, Any | None] = {}
        self._rels_cache: dict[str, dict[str, dict[str, str]]] = {}
        self.styles = Styles()
        self.numbering = Numbering()
        self.settings: dict[str, bool] = {"even_and_odd_headers": False, "track_revisions": False}

    def close(self) -> None:
        try:
            self._archive.close()
        except Exception:  # pragma: no cover - closing must never mask results
            pass

    def has_part(self, name: str) -> bool:
        return name in self._member_names

    def read_part_bytes(self, name: str) -> bytes | None:
        if name not in self._member_names:
            return None
        try:
            info = self._archive.getinfo(name)
            if info.file_size > MAX_XML_PART_BYTES:
                return None
            with self._archive.open(name) as handle:
                return handle.read(MAX_XML_PART_BYTES + 1)
        except (KeyError, OSError, zipfile.BadZipFile):
            return None

    def read_xml(self, name: str) -> Any | None:
        """Parse an XML part (cached); returns None when missing or malformed."""

        if name in self._xml_cache:
            return self._xml_cache[name]
        data = self.read_part_bytes(name)
        if data is None or len(data) > MAX_XML_PART_BYTES or etree is None:
            self._xml_cache[name] = None
            return None
        try:
            parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
            root = etree.fromstring(data, parser=parser)
        except Exception:
            root = None
        self._xml_cache[name] = root
        return root

    def rels_for(self, part_name: str) -> dict[str, dict[str, str]]:
        """Return relationship map ``{rId: {target, type, external, resolved}}``."""

        if part_name in self._rels_cache:
            return self._rels_cache[part_name]
        rels: dict[str, dict[str, str]] = {}
        root = self.read_xml(rels_path_for(part_name))
        if root is not None:
            directory = posixpath.dirname(part_name)
            for node in root.findall(f"{{{REL}}}Relationship"):
                rel_id = node.get("Id")
                target = node.get("Target") or ""
                if not rel_id:
                    continue
                external = (node.get("TargetMode") or "").lower() == "external"
                if external:
                    resolved = target
                elif target.startswith("/"):
                    resolved = target.lstrip("/")
                else:
                    resolved = posixpath.normpath(posixpath.join(directory, target))
                rels_node = {
                    "target": target,
                    "type": node.get("Type") or "",
                    "external": "true" if external else "false",
                    "resolved": resolved,
                }
                rels[rel_id] = rels_node
        self._rels_cache[part_name] = rels
        return rels

    def relationship_target(self, part_name: str, rel_id: str | None) -> str | None:
        if not rel_id:
            return None
        rel = self.rels_for(part_name).get(rel_id)
        return rel["resolved"] if rel else None

    def document_root(self) -> Any:
        """Plain lxml tree for ``word/document.xml`` (no python-docx xpath overrides)."""

        root = self.read_xml("word/document.xml")
        if root is None:
            return self.document.element
        return root


def open_docx(detection: Detection) -> OpenedDocx:
    """Open and validate a DOCX package using python-docx + raw OPC access."""

    docx_module = require_docx()
    path: Path = detection.path
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise corrupt_docx_error(detection, reason="corrupt-zip") from None
    try:
        names = set(archive.namelist())
        if "word/document.xml" not in names:
            raise not_docx_error(detection, reason="missing-document")
        if "word/document.xml" in names:
            try:
                info = archive.getinfo("word/document.xml")
                if info.file_size > MAX_XML_PART_BYTES:
                    raise corrupt_docx_error(detection, reason="part-too-large")
                raw_document = archive.read("word/document.xml")
                if etree is None:
                    raise corrupt_docx_error(detection, reason="missing-lxml")
                parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
                root = etree.fromstring(raw_document, parser=parser)
                if root.tag != wtag("document"):
                    raise not_docx_error(detection, reason="invalid-root")
            except UnsupportedInputError:
                raise
            except Exception:
                raise corrupt_docx_error(detection, reason="malformed-document") from None
        try:
            document = docx_module.Document(str(path))
        except Exception:
            raise corrupt_docx_error(detection, reason="python-docx-open-failed") from None
        opened = OpenedDocx(
            detection=detection,
            document=document,
            archive=archive,
            member_names=names,
        )
        opened.styles = parse_styles(opened.read_xml("word/styles.xml"))
        opened.numbering = parse_numbering(opened.read_xml("word/numbering.xml"))
        opened.settings = parse_settings(opened.read_xml("word/settings.xml"))
        return opened
    except Exception:
        archive.close()
        raise
