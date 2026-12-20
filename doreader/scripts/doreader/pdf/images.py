"""Extract embedded images from PDF pages with deterministic naming and dedupe."""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..result import CommandOutput, UsageError
from ..util.hashing import sha256_bytes
from ..util.pages import format_page_list, parse_page_spec
from ..util.paths import default_out_dir
from ..util.slug import slugify
from .common import (
    corrupt_pdf_error,
    ensure_pdf_document,
    open_pdf,
    require_pymupdf,
    with_markdown_notices,
)

MAX_IMAGE_BYTES = 50 * 1024 * 1024  # 50 MiB per extracted image
MAX_IMAGES = 500
IMAGES_META_FILENAME = "images.json"
_EXT_RE = re.compile(r"^[a-z0-9]{1,5}$")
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
}


@dataclass(frozen=True)
class ExtractedPdfImage:
    sha256: str
    data: bytes
    ext: str
    width: int
    height: int
    pages: list[int]
    xrefs: list[int]

    @property
    def size_bytes(self) -> int:
        return len(self.data)


@dataclass
class PdfImagesResult:
    images: list[ExtractedPdfImage]
    pages_total: int
    pages: list[int]
    repaired: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class WrittenImages:
    images_dir: Path
    images_json: Path
    entries: list[dict[str, Any]]
    image_paths: list[Path]


def image_filename(index: int, ext: str) -> str:
    return f"image-{index:03d}.{ext}"


def _image_info_from_pillow(data: bytes) -> tuple[str | None, int | None, int | None]:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            fmt = (image.format or "").lower()
            width, height = image.size
            return _FORMAT_TO_EXT.get(fmt, fmt or None), int(width), int(height)
    except Exception:  # noqa: BLE001 - best effort only
        return None, None, None


def _resolve_extension(raw_ext: Any, data: bytes) -> tuple[str, int | None, int | None]:
    candidate = str(raw_ext or "").strip().lower().lstrip(".")
    pillow_fmt, pillow_w, pillow_h = _image_info_from_pillow(data)
    if _EXT_RE.match(candidate):
        return candidate, pillow_w, pillow_h
    if pillow_fmt and _EXT_RE.match(pillow_fmt):
        return pillow_fmt, pillow_w, pillow_h
    return "bin", pillow_w, pillow_h


def extract_pdf_images(
    detection: Detection,
    *,
    pages_spec: str | None,
    password: str | None,
) -> PdfImagesResult:
    """Collect unique embedded images from the selected pages."""

    require_pymupdf()
    opened = open_pdf(detection, command="images", password=password)
    warnings: list[str] = []
    try:
        ensure_pdf_document(opened, command="images")
        doc = opened.doc
        try:
            page_count = int(doc.page_count)
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        try:
            selected = parse_page_spec(pages_spec, page_count)
        except UsageError as exc:
            if not exc.next and page_count:
                exc.next = [f'doreader images "{detection.path}" --pages 1-{page_count}']
            raise

        by_sha: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        xref_cache: dict[int, str | None] = {}

        for page_number in selected:
            try:
                page = doc[page_number - 1]
                page_images = page.get_images(full=True) or []
            except Exception:  # noqa: BLE001
                raise corrupt_pdf_error(detection) from None
            for info in page_images:
                if not info:
                    continue
                xref = int(info[0])
                if xref <= 0:
                    continue
                if xref in xref_cache:
                    digest = xref_cache[xref]
                    if digest and digest in by_sha:
                        record = by_sha[digest]
                        if page_number not in record["pages"]:
                            record["pages"].append(page_number)
                        if xref not in record["xrefs"]:
                            record["xrefs"].append(xref)
                    continue
                try:
                    extracted = doc.extract_image(xref)
                except Exception:  # noqa: BLE001
                    xref_cache[xref] = None
                    warnings.append(
                        f"Halaman {page_number}: gambar (xref {xref}) tidak dapat diekstrak."
                    )
                    continue
                if not extracted or not extracted.get("image"):
                    xref_cache[xref] = None
                    continue
                data = bytes(extracted["image"])
                digest = sha256_bytes(data)
                xref_cache[xref] = digest
                if digest in by_sha:
                    record = by_sha[digest]
                    if page_number not in record["pages"]:
                        record["pages"].append(page_number)
                    if xref not in record["xrefs"]:
                        record["xrefs"].append(xref)
                    continue
                if len(order) >= MAX_IMAGES:
                    warnings.append(
                        f"Batas {MAX_IMAGES} gambar unik tercapai; gambar berikutnya dilewati."
                    )
                    continue
                if len(data) > MAX_IMAGE_BYTES:
                    warnings.append(
                        f"Halaman {page_number}: gambar (xref {xref}) berukuran "
                        f"{len(data)} byte melebihi batas {MAX_IMAGE_BYTES} byte; dilewati."
                    )
                    continue
                ext, pillow_w, pillow_h = _resolve_extension(extracted.get("ext"), data)
                width = int(extracted.get("width") or pillow_w or 0)
                height = int(extracted.get("height") or pillow_h or 0)
                record = {
                    "sha256": digest,
                    "data": data,
                    "ext": ext,
                    "width": width,
                    "height": height,
                    "pages": [page_number],
                    "xrefs": [xref],
                }
                by_sha[digest] = record
                order.append(digest)

        images = [
            ExtractedPdfImage(
                sha256=record["sha256"],
                data=record["data"],
                ext=record["ext"],
                width=record["width"],
                height=record["height"],
                pages=list(record["pages"]),
                xrefs=list(record["xrefs"]),
            )
            for digest in order
            for record in [by_sha[digest]]
        ]
        return PdfImagesResult(
            images=images,
            pages_total=page_count,
            pages=list(selected),
            repaired=opened.repaired,
            warnings=warnings,
        )
    finally:
        opened.close()


def write_pdf_images(
    images_dir: str | Path,
    images: list[ExtractedPdfImage],
    *,
    pages: list[int],
    page_count: int,
) -> WrittenImages:
    """Write unique images and ``images.json`` to ``images_dir``."""

    target = Path(images_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    for stale in target.glob("image-*"):
        if stale.is_file():
            stale.unlink()
    images_json = target / IMAGES_META_FILENAME
    if images_json.exists():
        images_json.unlink()

    entries: list[dict[str, Any]] = []
    paths: list[Path] = []
    for index, image in enumerate(images, start=1):
        filename = image_filename(index, image.ext)
        image_path = target / filename
        image_path.write_bytes(image.data)
        paths.append(image_path)
        entries.append(
            {
                "index": index,
                "file": filename,
                "format": image.ext,
                "width": image.width,
                "height": image.height,
                "size_bytes": image.size_bytes,
                "sha256": image.sha256,
                "page": image.pages[0] if image.pages else None,
                "pages": list(image.pages),
                "xrefs": list(image.xrefs),
                "path": str(image_path),
            }
        )
    payload = {
        "schema_version": "1.0",
        "format": "pdf",
        "pages_total": page_count,
        "pages": list(pages),
        "count": len(entries),
        "images": entries,
    }
    images_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return WrittenImages(
        images_dir=target,
        images_json=images_json,
        entries=entries,
        image_paths=paths,
    )


def render_images_markdown(data: dict[str, Any], *, out_dir: str) -> str:
    images = data.get("images") or []
    if not images:
        return "doreader images\nTidak ada gambar tertanam pada halaman yang dipilih.\n"
    lines = [f"doreader images - {len(images)} gambar unik"]
    for item in images:
        pages = item.get("pages") or []
        page_label = format_page_list(pages) if pages else "?"
        lines.append(
            f"- Gambar {item['index']}: hal. {page_label} | {item['format']} "
            f"{item['width']}x{item['height']} | {item['size_bytes']} byte | {item['path']}"
        )
    lines.append(f"Manifest: {Path(out_dir) / IMAGES_META_FILENAME}")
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
) -> CommandOutput:
    """Handler for ``doreader images <file>`` (PDF; DOCX in E6)."""

    result = extract_pdf_images(detection, pages_spec=pages_spec, password=password)
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    if result.repaired:
        warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
    warnings.extend(result.warnings)
    if ocr_images:
        warnings.append(
            "--ocr-images belum tersedia pada milestone ini; gambar diekstrak tanpa OCR. "
            "Gunakan 'doreader ocr' pada PDF scan atau 'doreader pages' untuk membaca visual."
        )

    bundle_root = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(slugify(detection.path.stem))
    )
    images_dir = bundle_root / "images"
    written = write_pdf_images(
        images_dir,
        result.images,
        pages=result.pages,
        page_count=result.pages_total,
    )
    images_data: list[dict[str, Any]] = []
    for entry, image_path in zip(written.entries, written.image_paths, strict=True):
        enriched = dict(entry)
        enriched["path"] = str(image_path)
        images_data.append(enriched)

    data: dict[str, Any] = {
        "format": "pdf",
        "pages_total": result.pages_total,
        "pages": result.pages,
        "count": len(images_data),
        "out_dir": str(written.images_dir),
        "images_json": str(written.images_json),
        "images": images_data,
    }
    return CommandOutput(
        data=data,
        markdown=with_markdown_notices(
            render_images_markdown(data, out_dir=str(written.images_dir)),
            warnings=warnings,
        ),
        source=detection.to_source(),
        warnings=warnings,
        next=[],
    )
