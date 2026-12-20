"""Render selected PDF pages to PNG (visual fallback for difficult layouts)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..result import CommandOutput, UsageError
from ..util.pages import parse_page_spec
from ..util.paths import default_out_dir
from ..util.slug import slugify
from .common import (
    corrupt_pdf_error,
    ensure_pdf_document,
    open_pdf,
    require_pymupdf,
    with_markdown_notices,
)

DEFAULT_DPI = 150
MIN_DPI = 36
MAX_DPI = 600


@dataclass(frozen=True)
class RenderedPage:
    page: int
    path: Path
    width_px: int
    height_px: int
    size_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "path": str(self.path),
            "width_px": self.width_px,
            "height_px": self.height_px,
            "size_bytes": self.size_bytes,
        }


@dataclass
class RenderedPagesResult:
    pages_total: int
    pages: list[int]
    dpi: int
    out_dir: Path
    files: list[RenderedPage]
    repaired: bool


def page_filename(page: int) -> str:
    """Deterministic PNG filename for a 1-based page number."""

    return f"page-{page:03d}.png"


def validate_dpi(dpi: int) -> int:
    if not isinstance(dpi, int) or dpi < MIN_DPI or dpi > MAX_DPI:
        raise UsageError(
            f"--dpi harus berupa bilangan bulat antara {MIN_DPI} dan {MAX_DPI}: {dpi!r}.",
            hint=f"Contoh: --dpi {DEFAULT_DPI}.",
            next=["doreader pages --help"],
        )
    return dpi


def render_pdf_pages(
    detection: Detection,
    *,
    pages_spec: str | None,
    dpi: int,
    out_dir: str | None,
    password: str | None,
    command: str = "pages",
) -> RenderedPagesResult:
    """Render selected PDF pages to ``page-NNN.png`` inside ``out_dir``."""

    dpi = validate_dpi(dpi)
    require_pymupdf()
    opened = open_pdf(detection, command=command, password=password)
    try:
        ensure_pdf_document(opened, command=command)
        doc = opened.doc
        try:
            page_count = int(doc.page_count)
        except Exception:  # noqa: BLE001
            raise corrupt_pdf_error(detection) from None
        try:
            selected = parse_page_spec(pages_spec, page_count)
        except UsageError as exc:
            if not exc.next and page_count:
                exc.next = [f'doreader {command} "{detection.path}" --pages 1-{page_count}']
            raise

        target = (
            Path(out_dir).expanduser().resolve()
            if out_dir
            else default_out_dir(slugify(detection.path.stem)) / "pages"
        )
        target.mkdir(parents=True, exist_ok=True)
        rendered: list[RenderedPage] = []
        for number in selected:
            try:
                page = doc[number - 1]
                pixmap = page.get_pixmap(dpi=dpi)
                png_path = target / page_filename(number)
                png_path.write_bytes(pixmap.tobytes("png"))
            except Exception:  # noqa: BLE001 - convert PyMuPDF failures to structured error
                raise corrupt_pdf_error(detection) from None
            rendered.append(
                RenderedPage(
                    page=number,
                    path=png_path,
                    width_px=int(pixmap.width),
                    height_px=int(pixmap.height),
                    size_bytes=png_path.stat().st_size,
                )
            )
        return RenderedPagesResult(
            pages_total=page_count,
            pages=list(selected),
            dpi=dpi,
            out_dir=target,
            files=rendered,
            repaired=opened.repaired,
        )
    finally:
        opened.close()


def render_pages_markdown(data: dict[str, Any]) -> str:
    files = data.get("files") or []
    lines = [
        f"doreader pages - {len(files)} halaman dirender ({data.get('dpi')} DPI)",
    ]
    for item in files:
        lines.append(
            f"- hal. {item['page']}: {item['path']} ({item['width_px']}x{item['height_px']} px)"
        )
    return "\n".join(lines) + "\n"


def run_pages_command(
    detection: Detection,
    *,
    pages_spec: str | None,
    dpi: int,
    out_dir: str | None,
    password: str | None,
) -> CommandOutput:
    """Handler for ``doreader pages <file>`` (PDF)."""

    result = render_pdf_pages(
        detection,
        pages_spec=pages_spec,
        dpi=dpi,
        out_dir=out_dir,
        password=password,
    )
    warnings: list[str] = []
    if not detection.extension_ok:
        warnings.append(
            f"Ekstensi file '{detection.extension}' tidak sesuai dengan format sebenarnya "
            f"({detection.format})."
        )
    if result.repaired:
        warnings.append("PDF rusak ringan terdeteksi dan dipulihkan otomatis.")
    files = [item.to_dict() for item in result.files]
    data: dict[str, Any] = {
        "format": "pdf",
        "pages_total": result.pages_total,
        "pages": result.pages,
        "dpi": result.dpi,
        "out_dir": str(result.out_dir),
        "count": len(files),
        "files": files,
    }
    return CommandOutput(
        data=data,
        markdown=with_markdown_notices(
            render_pages_markdown(data),
            warnings=warnings,
        ),
        source=detection.to_source(),
        warnings=warnings,
        next=[],
    )
