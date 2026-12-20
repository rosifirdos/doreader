"""Generate synthetic document fixtures (no personal data, deterministic).

Can be run standalone to materialise samples for manual testing::

    python tests/fixtures/generate_fixtures.py [out_dir]

Default standalone output: ``tests/fixtures/samples/`` (git-ignored).
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

PDF_BYTES = b"%PDF-1.4\n"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_pdf_text(path: Path, pages: int = 2) -> Path:
    """Create a small valid PDF with real text using PyMuPDF."""

    try:
        import pymupdf
    except ImportError:  # pragma: no cover - older PyMuPDF
        import fitz as pymupdf  # type: ignore[no-redef]
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), f"Halaman {number}: Laporan sintetis doreader.")
        page.insert_text((72, 100), "Tabel 1: Anggaran (juta rupiah)")
    doc.save(str(path))
    doc.close()
    return path


def make_docx(path: Path, *, title: str = "Proposal Sintetis") -> Path:
    """Create a small valid DOCX using python-docx."""

    from docx import Document

    document = Document()
    document.add_heading(title, level=1)
    document.add_paragraph("Paragraf pertama dokumen sintetis untuk pengujian.")
    document.add_heading("Ringkasan", level=2)
    document.add_paragraph("Isi ringkasan: anggaran, jadwal, dan risiko.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Nilai"
    table.cell(1, 0).text = "Anggaran"
    table.cell(1, 1).text = "100"
    document.save(str(path))
    return path


def make_zip(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.writestr(name, f"stub for {name}\n")
    return path


def make_ole_stub(path: Path, stream_name: str | None) -> Path:
    """OLE compound-file header followed by optional UTF-16LE stream name."""

    payload = OLE_MAGIC + b"\x00" * 512
    if stream_name is not None:
        payload += stream_name.encode("utf-16le") + b"\x00\x00"
    return _write(path, payload)


def generate_all(out_dir: Path) -> Path:
    """Create every synthetic fixture inside ``out_dir`` and return the folder."""

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Supported, valid documents
    make_pdf_text(out_dir / "sample.pdf", pages=2)
    make_docx(out_dir / "sample.docx")
    make_pdf_text(out_dir / "laporan-ünicode.pdf", pages=1)

    # Extension does not match real content
    make_docx(out_dir / "fake.pdf")  # DOCX bytes with a .pdf name
    make_pdf_text(out_dir / "fake.docx", pages=1)  # PDF bytes with a .docx name
    _write(out_dir / "no-extension", PDF_BYTES + b"\n%%EOF\n")

    # Unsupported / special formats
    _write(out_dir / "empty.pdf", b"")
    _write(out_dir / "notes.txt", b"Catatan biasa tanpa format dokumen.\n" * 4)
    _write(out_dir / "page.html", b"<!DOCTYPE html><html><body>Halo</body></html>\n")
    _write(out_dir / "doc.rtf", b"{\\rtf1\\ansi Halo}\n")
    make_zip(out_dir / "plain.zip", ["readme.txt"])
    make_zip(out_dir / "xlsx-like.xlsx", ["[Content_Types].xml", "xl/workbook.xml"])
    make_zip(out_dir / "pptx-like.pptx", ["[Content_Types].xml", "ppt/presentation.xml"])
    make_zip(out_dir / "ooxml-unknown.docx", ["[Content_Types].xml", "custom/a.xml"])
    _write(out_dir / "corrupt.docx", b"PK\x03\x04" + b"\x00" * 32)
    make_ole_stub(out_dir / "legacy.doc", "WordDocument")
    make_ole_stub(out_dir / "legacy.xls", "Workbook")
    make_ole_stub(out_dir / "legacy.ppt", "PowerPoint Document")
    make_ole_stub(out_dir / "encrypted.docx", "EncryptedPackage")
    make_ole_stub(out_dir / "plain.ole", None)
    _write(out_dir / "binary.bin", bytes(range(256)))
    return out_dir


if __name__ == "__main__":  # pragma: no cover - manual helper
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "samples"
    generate_all(target)
    print(f"Fixtures ditulis ke: {target.resolve()}")
