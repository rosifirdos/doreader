"""Generate synthetic document fixtures (no personal data, deterministic).

Can be run standalone to materialise samples for manual testing::

    python tests/fixtures/generate_fixtures.py [out_dir]

Default standalone output: ``tests/fixtures/samples/`` (git-ignored).
"""

from __future__ import annotations

import io
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

PDF_BYTES = b"%PDF-1.4\n"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

# Password used for the synthetic encrypted fixture (safe to expose in tests).
FIXTURE_PASSWORD = "rahasia"

# E4 OCR fixtures: 3-page scan at 300 DPI (Latin id/en) and a hybrid PDF whose
# first two pages have a real text layer while page 3 is a scanned image.
SCAN_DPI = 300
SCAN_PAGE_LINES: tuple[tuple[str, ...], ...] = (
    (
        "Laporan Hasil Pemeriksaan Tahunan",
        "Perusahaan menyusun laporan keuangan setiap tahun.",
        "Audit internal memeriksa catatan transaksi dan aset.",
        "The finance team reviews every invoice and receipt.",
        "Semua dokumen disimpan dalam arsip digital yang aman.",
    ),
    (
        "Ringkasan Anggaran dan Realisasi Biaya",
        "Anggaran proyek mencakup biaya bahan dan tenaga kerja.",
        "Realisasi pengeluaran dicatat pada akhir setiap bulan.",
        "The project manager reports progress to the board.",
        "Setiap perubahan harga harus disetujui oleh komite.",
    ),
    (
        "Rencana Tindak Lanjut dan Evaluasi Mutu",
        "Tim teknis menguji sistem sebelum tahap produksi.",
        "Hasil pengujian dicatat dalam formulir kendali mutu.",
        "All corrective actions must be completed before release.",
        "Evaluasi tahunan membantu meningkatkan layanan publik.",
    ),
)
HYBRID_TEXT_PAGES: tuple[tuple[str, ...], ...] = (
    (
        "Halaman pertama laporan hibrida berisi teks lengkap.",
        "Laporan keuangan tahunan disusun oleh tim internal.",
        "Setiap angka diverifikasi sebelum dipublikasikan.",
        "The annual report summarizes revenue and operating cost.",
        "Paragraf tambahan memastikan lapisan teks cukup panjang.",
    ),
    (
        "Halaman kedua menjelaskan metode pengumpulan data.",
        "Survei dilakukan di lima wilayah dengan sampel acak.",
        "Hasil wawancara dicatat dan diperiksa ulang.",
        "The research team compares results across all regions.",
        "Kesimpulan sementara ditinjau oleh komite penasihat.",
    ),
)
HYBRID_SCAN_LINES: tuple[str, ...] = (
    "Halaman ketiga adalah hasil pindaian tanpa lapisan teks.",
    "Pemindai membaca dokumen kertas dengan resolusi tinggi.",
    "Gambar halaman disimpan sebagai satu berkas penuh.",
    "The scanned page requires optical character recognition.",
    "Verifikasi manual tetap disarankan untuk angka penting.",
)
HYBRID_SCAN_PAGE = 3


def _pymupdf():
    try:
        import pymupdf
    except ImportError:  # pragma: no cover - older PyMuPDF
        import fitz as pymupdf  # type: ignore[no-redef]
    return pymupdf


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_pdf_text(path: Path, pages: int = 2) -> Path:
    """Create a small valid PDF with real text using PyMuPDF."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), f"Halaman {number}: Laporan sintetis doreader.")
        page.insert_text((72, 100), "Tabel 1: Anggaran (juta rupiah)")
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_long(path: Path, pages: int = 20) -> Path:
    """Create a deterministic multi-page text PDF (used for recall/page-selection tests)."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text(
            (72, 72),
            f"Halaman {number}: Laporan sintetis doreader (kode H{number:03d}).",
        )
        page.insert_text((72, 100), f"Tabel {number}: Anggaran (juta rupiah)")
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_multicolumn(path: Path) -> Path:
    """Single page with a full-width header/footer and two independent columns."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 50),
        "Header Laporan Multi Kolom Sintetis untuk Pengujian Urutan Baca Doreader",
        fontsize=12,
    )
    for row in range(1, 7):
        y = 100 + (row - 1) * 30
        page.insert_text(
            (72, y),
            f"KIRI-{row}: isi kolom kiri baris {row}.",
            fontsize=11,
        )
        page.insert_text(
            (330, y),
            f"KANAN-{row}: isi kolom kanan baris {row}.",
            fontsize=11,
        )
    page.insert_text(
        (72, 800),
        "Footer dokumen sintetis doreader untuk pengujian urutan baca multi kolom.",
        fontsize=10,
    )
    doc.save(str(path))
    doc.close()
    return path


def _find_unicode_font() -> Path | None:
    """Locate a system TrueType font with ligature glyphs (best effort, cross-platform)."""

    candidates = [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ]
    for candidate in candidates:
        font_path = Path(candidate)
        if font_path.is_file():
            return font_path
    return None


def make_pdf_unicode(path: Path, *, font_path: Path | None = None) -> bool:
    """Create a PDF with typographic ligatures and odd spaces.

    Returns True when a Unicode TrueType font was available (so ligature glyphs
    are really present); False means only the Latin-1 odd-space line was written.
    """

    pymupdf = _pymupdf()
    font_path = font_path or _find_unicode_font()
    doc = pymupdf.open()
    page = doc.new_page()
    has_ligatures = False
    if font_path is not None:
        try:
            page.insert_text(
                (72, 72),
                "Berkas \ufb01le dan \ufb02ow o\ufb03ce (ligatur).",
                fontsize=11,
                fontname="doreader-unicode",
                fontfile=str(font_path),
            )
            has_ligatures = True
        except Exception:  # pragma: no cover - depends on font quirks
            has_ligatures = False
    page.insert_text((72, 110), "Kata\u00a0dengan\u00a0spasi\u00a0tak\u00a0biasa.", fontsize=11)
    doc.save(str(path))
    doc.close()
    return has_ligatures


def make_pdf_garbled(path: Path) -> Path:
    """PDF containing mojibake text (UTF-8 read as Latin-1) for the garbled heuristic."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    page = doc.new_page()
    lines = [
        "H\u00c3\u00a1lo mundo, informaci\u00c3\u00b3n p\u00c3\u00balica.",
        "L\u00c3\u00a1por\u00c3\u00a1n de \u00c3\u00a9xito y \u00c3\u00b3rden.",
        "\u00c3\u009alto \u00c3\u00a9xito, \u00c3\u00a9l \u00c3\u00a9xito, \u00c3\u00a9xito.",
    ]
    for index, line in enumerate(lines):
        page.insert_text((72, 72 + index * 24), line, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_rich(path: Path) -> Path:
    """4-page PDF with metadata, XMP packet and a nested bookmark outline."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    for number in range(1, 5):
        page = doc.new_page()
        page.insert_text((72, 72), f"Bagian {number}: Laporan Tahunan 2026", fontsize=14)
        page.insert_text(
            (72, 110),
            "Dokumen sintetis dengan metadata lengkap dan daftar isi bertingkat.",
            fontsize=11,
        )
    doc.set_metadata(
        {
            "title": "Laporan Tahunan 2026",
            "author": "Tim Riset",
            "subject": "Ringkasan Keuangan",
            "keywords": "laporan, keuangan, 2026",
            "creator": "doreader-fixture",
            "producer": "PyMuPDF",
            "creationDate": "D:20260115103000+07'00'",
            "modDate": "D:20260220120000Z",
        }
    )
    xmp = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:xmp="http://ns.adobe.com/xap/1.0/">\n'
        "   <dc:title><rdf:Alt><rdf:li xml:lang=\"x-default\">Laporan Tahunan 2026 XMP"
        "</rdf:li></rdf:Alt></dc:title>\n"
        "   <dc:creator><rdf:Seq><rdf:li>Tim Riset XMP</rdf:li></rdf:Seq></dc:creator>\n"
        "   <xmp:CreatorTool>doreader-fixture-xmp</xmp:CreatorTool>\n"
        "  </rdf:Description>\n"
        " </rdf:RDF>\n"
        "</x:xmpmeta>\n"
        '<?xpacket end="w"?>'
    )
    doc.set_xml_metadata(xmp)
    doc.set_toc(
        [
            [1, "Bab 1 Pendahuluan", 1],
            [2, "1.1 Latar Belakang", 1],
            [1, "Bab 2 Metode", 2],
            [2, "2.1 Data", 3],
            [1, "Lampiran", 4],
        ]
    )
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_mixed(path: Path) -> Path:
    """PDF with a full-text page, a page without text and an image page with a caption."""

    from PIL import Image

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    page_full = doc.new_page()
    page_full.insert_text(
        (72, 72),
        "Halaman pertama memiliki lapisan teks lengkap untuk pengujian klasifikasi text layer.",
        fontsize=11,
    )
    page_full.insert_text(
        (72, 100),
        "Paragraf kedua berisi kalimat tambahan dengan rincian anggaran dan jadwal.",
        fontsize=11,
    )

    doc.new_page()  # blank page: text_layer "none"

    image = Image.new("RGB", (600, 800), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    page_image = doc.new_page()
    page_image.insert_image(page_image.rect, stream=buffer.getvalue())
    page_image.insert_text((72, 820), "Pindaian terbatas", fontsize=10)
    doc.save(str(path))
    doc.close()
    return path


def _draw_grid_table(
    page,
    *,
    origin: tuple[float, float],
    col_widths: list[float],
    row_heights: list[float],
    cells: dict[tuple[int, int], str],
    spans: dict[tuple[int, int], tuple[int, int]] | None = None,
) -> None:
    """Draw a ruled table with optional merged cells (rowspan, colspan)."""

    spans = spans or {}
    x0, y0 = origin
    xs = [x0]
    for width in col_widths:
        xs.append(xs[-1] + width)
    ys = [y0]
    for height in row_heights:
        ys.append(ys[-1] + height)
    n_rows = len(row_heights)
    n_cols = len(col_widths)

    def merged_region(r0: int, c0: int) -> tuple[int, int]:
        return spans.get((r0, c0), (1, 1))

    # Vertical grid segments (skip interior divider inside a colspan merge).
    for col_line in range(n_cols + 1):
        x = xs[col_line]
        for row in range(n_rows):
            skip = False
            for (r0, c0), (rowspan, colspan) in spans.items():
                if colspan <= 1:
                    continue
                if r0 <= row < r0 + rowspan and c0 < col_line <= c0 + colspan - 1:
                    skip = True
                    break
            if not skip:
                page.draw_line((x, ys[row]), (x, ys[row + 1]), width=0.8)

    # Horizontal grid segments (skip interior divider inside a rowspan merge).
    for row_line in range(n_rows + 1):
        y = ys[row_line]
        for col in range(n_cols):
            skip = False
            for (r0, c0), (rowspan, colspan) in spans.items():
                if rowspan <= 1:
                    continue
                if c0 <= col < c0 + colspan and r0 < row_line <= r0 + rowspan - 1:
                    skip = True
                    break
            if not skip:
                page.draw_line((xs[col], y), (xs[col + 1], y), width=0.8)

    for (row, col), value in cells.items():
        rowspan, _colspan = merged_region(row, col)
        cell_x0 = xs[col]
        cell_y0 = ys[row]
        cell_y1 = ys[min(row + rowspan, n_rows)]
        baseline = (cell_y0 + cell_y1) / 2 + 3.5
        page.insert_text((cell_x0 + 6, baseline), value, fontsize=10)


def _render_text_page_png(lines: tuple[str, ...]) -> bytes:
    """Render ``lines`` as a 300 DPI page image (no text layer) using bundled PDF fonts."""

    pymupdf = _pymupdf()
    source = pymupdf.open()
    page = source.new_page(width=595, height=842)
    y = 120.0
    for index, line in enumerate(lines):
        if index == 0:
            page.insert_text((72, y), line, fontsize=16, fontname="hebo")
            y += 46.0
        else:
            page.insert_text((72, y), line, fontsize=12, fontname="helv")
            y += 32.0
    pixmap = page.get_pixmap(dpi=SCAN_DPI, alpha=False)
    raw_png = pixmap.tobytes("png")
    source.close()

    from PIL import Image

    with Image.open(io.BytesIO(raw_png)) as rendered:
        bilevel = rendered.convert("L").point(lambda pixel: 255 if pixel >= 180 else 0, mode="1")
        buffer = io.BytesIO()
        bilevel.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()


def _add_scanned_page(doc, lines: tuple[str, ...]) -> None:
    png_bytes = _render_text_page_png(lines)
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=png_bytes)


def make_pdf_scan(path: Path) -> Path:
    """3-page scanned PDF at 300 DPI with Latin Indonesian/English text (no text layer)."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    for lines in SCAN_PAGE_LINES:
        _add_scanned_page(doc, lines)
    doc.set_metadata({"title": "Pindaian Sintetis Doreader", "creator": "doreader-fixture"})
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_hybrid(path: Path) -> Path:
    """Hybrid PDF: pages 1-2 have a text layer, page 3 is a scanned image."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    for lines in HYBRID_TEXT_PAGES:
        page = doc.new_page(width=595, height=842)
        y = 96.0
        for index, line in enumerate(lines):
            page.insert_text(
                (72, y),
                line,
                fontsize=14 if index == 0 else 11,
                fontname="hebo" if index == 0 else "helv",
            )
            y += 28.0
    _add_scanned_page(doc, HYBRID_SCAN_LINES)
    doc.set_metadata({"title": "Laporan Hibrida Sintetis", "creator": "doreader-fixture"})
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_tables(path: Path) -> Path:
    """3-page PDF with one simple ruled table per page (golden tables fixture)."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    specs = [
        (
            "Laporan tabel sintetis halaman 1.",
            ["Item", "Nilai"],
            [150, 120],
            {"Item": "Item", "Nilai": "Nilai"},
            [
                ["Item", "Nilai"],
                ["Anggaran", "100"],
                ["Realisasi", "90"],
            ],
        ),
        (
            "Laporan tabel sintetis halaman 2.",
            ["Kode", "Nama", "Status"],
            [80, 150, 100],
            {},
            [
                ["Kode", "Nama", "Status"],
                ["A-01", "Pembelian", "Selesai"],
                ["A-02", "Penjualan", "Proses"],
                ["A-03", "Gudang", "Selesai"],
            ],
        ),
        (
            "Laporan tabel sintetis halaman 3.",
            ["Kuartal", "Pendapatan", "Beban"],
            [90, 110, 100],
            {},
            [
                ["Kuartal", "Pendapatan", "Beban"],
                ["Q1", "1000", "800"],
                ["Q2", "1200", "900"],
            ],
        ),
    ]
    for caption, _header, widths, _unused, rows in specs:
        page = doc.new_page()
        page.insert_text((72, 40), caption, fontsize=11)
        cells = {
            (row_index, col_index): str(value)
            for row_index, row in enumerate(rows)
            for col_index, value in enumerate(row)
        }
        _draw_grid_table(
            page,
            origin=(72, 60),
            col_widths=widths,
            row_heights=[26] * len(rows),
            cells=cells,
        )
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_merged_table(path: Path) -> Path:
    """PDF table containing a colspan cell and a rowspan cell."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 40), "Tabel dengan sel gabungan sintetis.", fontsize=11)
    spans = {
        (0, 0): (1, 1),
        (0, 1): (1, 2),
        (1, 0): (2, 1),
        (1, 1): (1, 1),
        (1, 2): (1, 1),
        (2, 1): (1, 1),
        (2, 2): (1, 1),
        (3, 0): (1, 1),
        (3, 1): (1, 1),
        (3, 2): (1, 1),
    }
    cells = {
        (0, 0): "A",
        (0, 1): "BC",
        (1, 0): "X",
        (1, 1): "1",
        (1, 2): "2",
        (2, 1): "3",
        (2, 2): "4",
        (3, 0): "P",
        (3, 1): "Q",
        (3, 2): "R",
    }
    _draw_grid_table(
        page,
        origin=(72, 60),
        col_widths=[100, 100, 100],
        row_heights=[30, 30, 30, 30],
        cells=cells,
        spans=spans,
    )
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_images(path: Path) -> Path:
    """PDF with two embedded images; the PNG also appears on page 2 (duplicate)."""

    from PIL import Image, ImageDraw

    pymupdf = _pymupdf()
    png = Image.new("RGB", (120, 80), (220, 40, 40))
    ImageDraw.Draw(png).rectangle((10, 10, 60, 40), fill=(255, 255, 255))
    png_buffer = io.BytesIO()
    png.save(png_buffer, format="PNG")
    png_bytes = png_buffer.getvalue()

    jpeg = Image.new("RGB", (200, 100), (30, 90, 200))
    ImageDraw.Draw(jpeg).ellipse((20, 20, 100, 80), fill=(240, 200, 30))
    jpeg_buffer = io.BytesIO()
    jpeg.save(jpeg_buffer, format="JPEG", quality=85)
    jpeg_bytes = jpeg_buffer.getvalue()

    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text((72, 50), "Halaman dengan gambar tertanam.", fontsize=11)
    page1.insert_image(pymupdf.Rect(72, 80, 192, 160), stream=png_bytes)
    page1.insert_image(pymupdf.Rect(72, 200, 272, 300), stream=jpeg_bytes)

    page2 = doc.new_page()
    page2.insert_text((72, 50), "Halaman kedua memakai gambar yang sama.", fontsize=11)
    page2.insert_image(pymupdf.Rect(72, 80, 192, 160), stream=png_bytes)
    doc.save(str(path))
    doc.close()
    return path


def make_pdf_encrypted(path: Path, *, password: str = FIXTURE_PASSWORD) -> Path:
    """Encrypted PDF (AES-256) whose user password is ``password``."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    for number in range(1, 3):
        page = doc.new_page()
        page.insert_text((72, 72), f"Halaman {number}: dokumen rahasia sintetis.")
        page.insert_text((72, 100), "Isi kedua dokumen rahasia untuk pengujian.")
    doc.set_metadata({"title": "Dokumen Rahasia", "author": "Tim Keamanan"})
    doc.set_toc([[1, "Bab Rahasia", 1], [1, "Lampiran Rahasia", 2]])
    doc.save(
        str(path),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw=password,
        owner_pw="pemilik-dokumen",
    )
    doc.close()
    return path


def make_pdf_light_corrupt(path: Path) -> Path:
    """Valid text PDF with a broken ``startxref`` offset (PyMuPDF repairs it)."""

    pymupdf = _pymupdf()
    doc = pymupdf.open()
    for number in range(1, 4):
        page = doc.new_page()
        page.insert_text((72, 72), f"Halaman {number}: laporan sintetis untuk uji perbaikan.")
        page.insert_text((72, 100), "Baris kedua berisi teks yang harus tetap terbaca.")
    data = doc.tobytes()
    doc.close()
    index = data.rfind(b"startxref")
    if index != -1:
        match = re.match(rb"startxref\s+(\d+)", data[index:])
        if match:
            data = data[:index] + b"startxref\n000000" + data[index + match.end() :]
    return _write(path, data)


def make_pdf_total_corrupt(path: Path) -> Path:
    """PDF-magic garbage that cannot be opened or repaired."""

    return _write(path, b"%PDF-1.7\n" + bytes(range(256)) * 4)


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


_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_APP_NS = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"


def _docx_read_parts(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _docx_write_parts(path: Path, parts: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(parts):
            archive.writestr(name, parts[name])


def _docx_add_relationship(
    parts: dict[str, bytes],
    rels_name: str,
    rel_type: str,
    target: str,
    *,
    target_mode: str | None = None,
) -> str:
    from lxml import etree

    root = etree.fromstring(parts[rels_name])
    existing = {element.get("Id") for element in root}
    index = 1
    while f"rId{index}" in existing:
        index += 1
    rel_id = f"rId{index}"
    node = etree.SubElement(root, f"{{{_REL_NS}}}Relationship")
    node.set("Id", rel_id)
    node.set("Type", rel_type)
    node.set("Target", target)
    if target_mode:
        node.set("TargetMode", target_mode)
    parts[rels_name] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    return rel_id


def _docx_add_content_type(
    parts: dict[str, bytes], part_name: str, content_type: str
) -> None:
    from lxml import etree

    root = etree.fromstring(parts["[Content_Types].xml"])
    for override in root.findall(f"{{{_CT_NS}}}Override"):
        if override.get("PartName") == f"/{part_name}":
            return
    node = etree.SubElement(root, f"{{{_CT_NS}}}Override")
    node.set("PartName", f"/{part_name}")
    node.set("ContentType", content_type)
    parts["[Content_Types].xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone=True
    )


def _docx_add_default_content_type(
    parts: dict[str, bytes], extension: str, content_type: str
) -> None:
    from lxml import etree

    root = etree.fromstring(parts["[Content_Types].xml"])
    for default in root.findall(f"{{{_CT_NS}}}Default"):
        if (default.get("Extension") or "").lower() == extension.lower():
            return
    node = etree.SubElement(root, f"{{{_CT_NS}}}Default")
    node.set("Extension", extension)
    node.set("ContentType", content_type)
    parts["[Content_Types].xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone=True
    )


def _docx_finalize_rich(path: Path) -> None:
    """Add footnotes, endnotes, comments, custom props and settings via raw OOXML."""

    from lxml import etree

    parts = _docx_read_parts(path)

    footnotes = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:footnotes xmlns:w="{_W_NS}">
  <w:footnote w:type="separator" w:id="-1">
    <w:p><w:r><w:separator/></w:r></w:p>
  </w:footnote>
  <w:footnote w:type="continuationSeparator" w:id="0">
    <w:p><w:r><w:continuationSeparator/></w:r></w:p>
  </w:footnote>
  <w:footnote w:id="1">
    <w:p><w:r><w:footnoteRef/></w:r>
    <w:r><w:t xml:space="preserve"> Catatan kaki pertama.</w:t></w:r></w:p>
  </w:footnote>
</w:footnotes>
"""
    endnotes = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:endnotes xmlns:w="{_W_NS}">
  <w:endnote w:type="separator" w:id="-1">
    <w:p><w:r><w:separator/></w:r></w:p>
  </w:endnote>
  <w:endnote w:type="continuationSeparator" w:id="0">
    <w:p><w:r><w:continuationSeparator/></w:r></w:p>
  </w:endnote>
  <w:endnote w:id="1">
    <w:p><w:r><w:endnoteRef/></w:r>
    <w:r><w:t xml:space="preserve"> Catatan akhir pertama.</w:t></w:r></w:p>
  </w:endnote>
</w:endnotes>
"""
    comments = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:comments xmlns:w="{_W_NS}">
  <w:comment w:id="0" w:author="Budi" w:date="2026-01-12T09:00:00Z" w:initials="B">
    <w:p><w:r><w:t>Perbaiki angka ini.</w:t></w:r></w:p>
  </w:comment>
</w:comments>
"""
    fmtid = "{D5CDD505-2E9C-101B-9397-08002B2CF9AE}"
    custom = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
 xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <property fmtid="{fmtid}" pid="2" name="Departemen">
    <vt:lpwstr>Keuangan</vt:lpwstr>
  </property>
  <property fmtid="{fmtid}" pid="3" name="Tingkat">
    <vt:lpwstr>Rahasia</vt:lpwstr>
  </property>
  <property fmtid="{fmtid}" pid="4" name="Revisi"><vt:i4>7</vt:i4></property>
</Properties>
"""
    parts["word/footnotes.xml"] = footnotes.encode("utf-8")
    parts["word/endnotes.xml"] = endnotes.encode("utf-8")
    parts["word/comments.xml"] = comments.encode("utf-8")
    parts["docProps/custom.xml"] = custom.encode("utf-8")

    _docx_add_content_type(
        parts,
        "word/footnotes.xml",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
    )
    _docx_add_content_type(
        parts,
        "word/endnotes.xml",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml",
    )
    _docx_add_content_type(
        parts,
        "word/comments.xml",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml",
    )
    _docx_add_content_type(
        parts,
        "docProps/custom.xml",
        "application/vnd.openxmlformats-officedocument.custom-properties+xml",
    )
    _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/footnotes",
        "footnotes.xml",
    )
    _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/endnotes",
        "endnotes.xml",
    )
    _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/comments",
        "comments.xml",
    )
    _docx_add_relationship(
        parts,
        "_rels/.rels",
        f"{_R_NS}/custom-properties",
        "docProps/custom.xml",
    )

    app_root = etree.fromstring(parts["docProps/app.xml"])
    company = app_root.find(f"{{{_APP_NS}}}Company")
    if company is None:
        company = etree.SubElement(app_root, f"{{{_APP_NS}}}Company")
    company.text = "PT Sintetis Nusantara"
    parts["docProps/app.xml"] = etree.tostring(
        app_root, xml_declaration=True, encoding="UTF-8", standalone=True
    )

    settings_root = etree.fromstring(parts["word/settings.xml"])
    if settings_root.find(f"{{{_W_NS}}}evenAndOddHeaders") is None:
        settings_root.append(etree.Element(f"{{{_W_NS}}}evenAndOddHeaders"))
    parts["word/settings.xml"] = etree.tostring(
        settings_root, xml_declaration=True, encoding="UTF-8", standalone=True
    )

    _docx_write_parts(path, parts)


def make_docx_minimal(path: Path) -> Path:
    """DOCX with paragraphs only: no tables, images, headers/footers or notes."""

    from docx import Document

    document = Document()
    document.add_paragraph("Dokumen minimal hanya berisi paragraf.")
    document.add_paragraph("Paragraf kedua tanpa tabel, gambar, atau header.")
    document.save(str(path))
    return path


def make_docx_rich(path: Path) -> Path:
    """Comprehensive DOCX fixture exercising every E5 feature."""

    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.text import WD_BREAK
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.shared import Inches
    from PIL import Image

    document = Document()
    props = document.core_properties
    props.title = "Laporan Lengkap Sintetis"
    props.subject = "Uji Epic E5"
    props.author = "Tim Doreader"
    props.keywords = "laporan, uji, docx"
    props.comments = "Fixture DOCX lengkap untuk pengujian E5."
    props.category = "Pengujian"
    props.last_modified_by = "Budi"
    props.revision = 3
    props.created = datetime(2026, 1, 12, 9, 0, 0)
    props.modified = datetime(2026, 1, 13, 10, 30, 0)

    # Section 1: headings, inline formatting, hyperlinks, lists, page break, text box.
    document.add_heading("Laporan Lengkap", level=1)
    paragraph = document.add_paragraph()
    paragraph.add_run("Paragraf dengan ")
    bold = paragraph.add_run("tebal")
    bold.bold = True
    paragraph.add_run(" dan ")
    italic = paragraph.add_run("miring")
    italic.italic = True
    paragraph.add_run(" serta ")
    both = paragraph.add_run("keduanya")
    both.bold = True
    both.italic = True
    paragraph.add_run(".")

    link_para = document.add_paragraph()
    link_rid = document.part.relate_to(
        "https://example.com/laporan", RT.HYPERLINK, is_external=True
    )
    link_para._p.append(
        parse_xml(
            f'<w:hyperlink {nsdecls("w", "r")} r:id="{link_rid}">'
            "<w:r><w:t>Tautan Luar</w:t></w:r></w:hyperlink>"
        )
    )
    link_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:t xml:space="preserve"> dan </w:t></w:r>'
        )
    )
    link_para._p.append(
        parse_xml(
            f'<w:hyperlink {nsdecls("w")} w:anchor="bagian-dua">'
            "<w:r><w:t>Ke Bagian Dua</w:t></w:r></w:hyperlink>"
        )
    )

    outline_para = document.add_paragraph()
    ppr = outline_para._p.get_or_add_pPr()
    outline = OxmlElement("w:outlineLvl")
    outline.set(qn("w:val"), "1")
    ppr.append(outline)
    outline_para.add_run("Heading dari Outline")

    document.add_paragraph("Poin bullet pertama", style="List Bullet")
    document.add_paragraph("Sub poin bullet", style="List Bullet 2")
    document.add_paragraph("Poin bernomor pertama", style="List Number")
    document.add_paragraph("Sub poin bernomor", style="List Number 2")
    document.add_paragraph("Poin bernomor kedua", style="List Number")

    document.add_paragraph("Paragraf sebelum jeda halaman.")
    break_para = document.add_paragraph()
    break_para.add_run().add_break(WD_BREAK.PAGE)
    document.add_paragraph("Paragraf sesudah jeda halaman.")

    textbox_para = document.add_paragraph()
    textbox_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml">'
            "<w:pict><v:shape style=\"width:200pt;height:40pt\">"
            "<v:textbox><w:txbxContent>"
            "<w:p><w:r><w:t>Isi kotak teks</w:t></w:r></w:p>"
            "</w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
        )
    )

    footnote_para = document.add_paragraph("Paragraf dengan catatan kaki")
    footnote_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:footnoteReference w:id="1"/></w:r>'
        )
    )
    endnote_para = document.add_paragraph("Paragraf dengan catatan akhir")
    endnote_para._p.append(
        parse_xml(f'<w:r {nsdecls("w")}><w:endnoteReference w:id="1"/></w:r>')
    )

    comment_para = document.add_paragraph()
    comment_para._p.append(
        parse_xml(f'<w:commentRangeStart {nsdecls("w")} w:id="0"/>')
    )
    comment_para.add_run("Kalimat yang memerlukan komentar.")
    comment_para._p.append(
        parse_xml(f'<w:commentRangeEnd {nsdecls("w")} w:id="0"/>')
    )
    comment_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:commentReference w:id="0"/></w:r>'
        )
    )

    tracked_para = document.add_paragraph()
    tracked_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:t xml:space="preserve">Kalimat </w:t></w:r>'
        )
    )
    tracked_para._p.append(
        parse_xml(
            f'<w:ins {nsdecls("w")} w:id="1" w:author="Budi" '
            'w:date="2026-01-12T09:00:00Z"><w:r><w:t>tambahan</w:t></w:r></w:ins>'
        )
    )
    tracked_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:t xml:space="preserve"> normal </w:t></w:r>'
        )
    )
    tracked_para._p.append(
        parse_xml(
            f'<w:del {nsdecls("w")} w:id="2" w:author="Budi" '
            'w:date="2026-01-12T09:00:00Z"><w:r><w:delText>dihapus</w:delText>'
            "</w:r></w:del>"
        )
    )
    tracked_para._p.append(
        parse_xml(f'<w:r {nsdecls("w")}><w:t xml:space="preserve"> final.</w:t></w:r>')
    )

    image_buffer = io.BytesIO()
    Image.new("RGB", (40, 20), (200, 30, 30)).save(image_buffer, format="PNG")
    image_buffer.seek(0)
    image_para = document.add_paragraph()
    image_para.add_run().add_picture(image_buffer, width=Inches(0.5))
    for doc_pr in image_para._p.iter(qn("wp:docPr")):
        doc_pr.set("descr", "Logo sintetis")

    # Table 1: tblHeader + horizontal (gridSpan) and vertical (vMerge) merges.
    table = document.add_table(rows=4, cols=3)
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Nilai"
    table.cell(0, 2).text = "Catatan"
    row_pr = table.rows[0]._tr.get_or_add_trPr()
    row_pr.append(OxmlElement("w:tblHeader"))

    table.cell(1, 0).merge(table.cell(1, 1)).text = "Gabungan"
    table.cell(1, 2).text = "X"
    table.cell(2, 0).merge(table.cell(3, 0)).text = "Vertikal"
    table.cell(2, 1).text = "10"
    table.cell(2, 2).text = "A"
    table.cell(3, 1).text = "20"
    table.cell(3, 2).text = "B"

    # Table 2 with a nested table inside cell (1, 1).
    outer = document.add_table(rows=2, cols=2)
    outer.cell(0, 0).text = "Induk"
    outer.cell(0, 1).text = "Nilai"
    outer.cell(1, 0).text = "Sel berisi tabel"
    nested = outer.cell(1, 1).add_table(rows=2, cols=2)
    nested.cell(0, 0).text = "Sub A"
    nested.cell(0, 1).text = "Sub B"
    nested.cell(1, 0).text = "1"
    nested.cell(1, 1).text = "2"

    # Section 2: linked headers/footers inherit section 1; explicit ones differ.
    document.add_section(WD_SECTION.NEW_PAGE)
    document.add_heading("Bab Dua", level=1)
    document.add_paragraph("Paragraf bagian kedua.")

    first, second = document.sections
    first.different_first_page_header_footer = True
    first.header.paragraphs[0].text = "Header Bagian Satu"
    first.first_page_header.paragraphs[0].text = "Header Pertama Satu"
    first.even_page_header.paragraphs[0].text = "Header Genap Satu"
    footer_para = first.footer.paragraphs[0]
    footer_para.text = ""
    footer_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:t xml:space="preserve">Halaman </w:t></w:r>'
        )
    )
    footer_para._p.append(
        parse_xml(
            f'<w:fldSimple {nsdecls("w")} w:instr=" PAGE ">'
            "<w:r><w:t>1</w:t></w:r></w:fldSimple>"
        )
    )
    footer_para._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:t xml:space="preserve"> dari </w:t></w:r>'
        )
    )
    footer_para._p.append(
        parse_xml(
            f'<w:fldSimple {nsdecls("w")} w:instr=" NUMPAGES ">'
            "<w:r><w:t>2</w:t></w:r></w:fldSimple>"
        )
    )

    second.different_first_page_header_footer = True
    second.header.is_linked_to_previous = False
    second.header.paragraphs[0].text = "Header Bagian Dua"
    second.first_page_header.is_linked_to_previous = False
    second.first_page_header.paragraphs[0].text = "Header Pertama Dua"
    # second.even_page_header and second.footer stay linked to previous.

    document.save(str(path))
    _docx_finalize_rich(path)
    return path


def make_docx_images(path: Path) -> Path:
    """E6 fixture: 5 image occurrences (2 duplicates -> 3 unique files) + objects."""

    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Inches
    from PIL import Image

    def _image_bytes(fmt: str, size: tuple[int, int], color: tuple[int, int, int]) -> bytes:
        buffer = io.BytesIO()
        Image.new("RGB", size, color).save(buffer, format=fmt)
        return buffer.getvalue()

    data_a = _image_bytes("PNG", (40, 20), (200, 30, 30))
    data_b = _image_bytes("JPEG", (60, 30), (30, 160, 60))
    data_c = _image_bytes("PNG", (80, 40), (30, 60, 200))

    document = Document()
    document.add_heading("Dokumen Bergambar", level=1)
    para_a = document.add_paragraph("Gambar pertama: ")
    para_a.add_run().add_picture(io.BytesIO(data_a), width=Inches(0.5))
    for doc_pr in para_a._p.iter(qn("wp:docPr")):
        doc_pr.set("descr", "Logo merah")

    para_b = document.add_paragraph("Gambar kedua: ")
    para_b.add_run().add_picture(io.BytesIO(data_b), width=Inches(0.8))
    for doc_pr in para_b._p.iter(qn("wp:docPr")):
        doc_pr.set("descr", "Grafik hijau")

    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Kolom"
    table.cell(0, 1).text = "Gambar"
    table.cell(1, 0).text = "Isi"
    para_c = table.cell(1, 1).paragraphs[0]
    para_c.add_run().add_picture(io.BytesIO(data_c), width=Inches(0.6))
    for doc_pr in para_c._p.iter(qn("wp:docPr")):
        doc_pr.set("descr", "Foto tabel")

    duplicate_a = document.add_paragraph("Duplikat pertama: ")
    duplicate_a.add_run().add_picture(io.BytesIO(data_a), width=Inches(0.5))
    for doc_pr in duplicate_a._p.iter(qn("wp:docPr")):
        doc_pr.set("descr", "Logo merah salinan")

    duplicate_b = document.add_paragraph("Duplikat kedua: ")
    duplicate_b.add_run().add_picture(io.BytesIO(data_b), width=Inches(0.8))
    for doc_pr in duplicate_b._p.iter(qn("wp:docPr")):
        doc_pr.set("descr", "Grafik hijau salinan")

    document.save(str(path))

    # Add embedded objects (OLE, chart, SmartArt) via raw OOXML; never extracted.
    from lxml import etree

    parts = _docx_read_parts(path)
    chart_rel = _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/chart",
        "charts/chart1.xml",
    )
    ole_rel = _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/oleObject",
        "embeddings/oleObject1.bin",
    )
    diag_rels: list[tuple[str, str, str]] = []
    for rel_kind, filename in (
        ("diagramData", "diagrams/data1.xml"),
        ("diagramLayout", "diagrams/layout1.xml"),
        ("diagramQuickStyle", "diagrams/quickStyle1.xml"),
        ("diagramColors", "diagrams/colors1.xml"),
    ):
        rel_id = _docx_add_relationship(
            parts,
            "word/_rels/document.xml.rels",
            f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{rel_kind}",
            filename,
        )
        diag_rels.append((rel_kind, filename, rel_id))

    parts["word/charts/chart1.xml"] = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"/>'
    )
    parts["word/embeddings/oleObject1.bin"] = OLE_MAGIC + b"\x00" * 128
    for _rel_kind, filename, _rel_id in diag_rels:
        parts[f"word/{filename}"] = (
            b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            b'<root xmlns="http://schemas.openxmlformats.org/drawingml/2006/diagram"/>'
        )
    _docx_add_content_type(
        parts,
        "word/charts/chart1.xml",
        "application/vnd.openxmlformats-officedocument.drawingml.chart+xml",
    )
    _docx_add_content_type(
        parts,
        "word/embeddings/oleObject1.bin",
        "application/vnd.openxmlformats-officedocument.oleObject",
    )
    for _rel_kind, filename, _rel_id in diag_rels:
        _docx_add_content_type(
            parts,
            f"word/{filename}",
            "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml",
        )

    doc_root = etree.fromstring(parts["word/document.xml"])
    body = doc_root.find(f"{{{_W_NS}}}body")
    if body is not None:
        nsdecl = (
            f'xmlns:w="{_W_NS}" xmlns:r="{_R_NS}" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
            'xmlns:o="urn:schemas-microsoft-com:office:office" '
            'xmlns:v="urn:schemas-microsoft-com:vml"'
        )
        chart_xml = (
            f'<w:p {nsdecl}><w:r><w:t>Diagram penjualan</w:t></w:r>'
            '<w:r><w:drawing><wp:inline><wp:extent cx="100000" cy="80000"/>'
            '<wp:docPr id="901" name="Chart 1" descr="Grafik penjualan"/>'
            "<a:graphic><a:graphicData "
            'uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            f'<c:chart r:id="{chart_rel}"/>'
            "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
        )
        ole_xml = (
            f'<w:p {nsdecl}><w:r><w:t>Objek OLE tertanam</w:t></w:r>'
            '<w:r><w:object>'
            '<o:OLEObject Type="Embed" ProgID="Excel.Sheet.12" ShapeID="_x0000_i1025" '
            f'DrawAspect="Content" ObjectID="_1001" r:id="{ole_rel}"/>'
            "</w:object></w:r></w:p>"
        )
        smartart_xml = (
            f'<w:p {nsdecl}><w:r><w:t>Alur SmartArt</w:t></w:r>'
            '<w:r><w:drawing><wp:inline><wp:extent cx="120000" cy="60000"/>'
            '<wp:docPr id="902" name="SmartArt 1" descr="Alur proses"/>'
            "<a:graphic><a:graphicData "
            'uri="http://schemas.openxmlformats.org/drawingml/2006/diagram">'
            "<dgm:relIds "
            f'r:dm="{diag_rels[0][2]}" r:lo="{diag_rels[1][2]}" '
            f'r:qs="{diag_rels[2][2]}" r:cs="{diag_rels[3][2]}"/>'
            "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
        )
        sect_pr = body.find(f"{{{_W_NS}}}sectPr")
        for snippet in (chart_xml, ole_xml, smartart_xml):
            node = etree.fromstring(snippet)
            if sect_pr is not None:
                sect_pr.addprevious(node)
            else:
                body.append(node)
    parts["word/document.xml"] = etree.tostring(
        doc_root, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    _docx_write_parts(path, parts)
    return path


def make_docx_media_edge(path: Path) -> Path:
    """E6 edge fixture: EMF/WMF images plus a path-traversal media part name."""

    from docx import Document
    from lxml import etree
    from PIL import Image

    document = Document()
    document.add_paragraph("Dokumen dengan format media khusus.")
    document.save(str(path))

    buffer = io.BytesIO()
    Image.new("RGB", (24, 12), (90, 90, 90)).save(buffer, format="PNG")
    png_bytes = buffer.getvalue()
    emf_bytes = b"\x01\x00\x00\x00" + b"\x00" * 60 + b" EMF"
    wmf_bytes = b"\xd7\xcd\xc6\x9a" + b"\x00" * 40

    parts = _docx_read_parts(path)
    emf_rel = _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/image",
        "media/logo.emf",
    )
    wmf_rel = _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/image",
        "media/logo.wmf",
    )
    # Target contains traversal segments but resolves back inside word/media;
    # output names must still be deterministic image-NNN.<ext> under --out.
    traversal_rel = _docx_add_relationship(
        parts,
        "word/_rels/document.xml.rels",
        f"{_R_NS}/image",
        "media/../../word/media/safe.png",
    )
    parts["word/media/logo.emf"] = emf_bytes
    parts["word/media/logo.wmf"] = wmf_bytes
    parts["word/media/safe.png"] = png_bytes
    _docx_add_default_content_type(parts, "png", "image/png")
    _docx_add_default_content_type(parts, "emf", "image/x-emf")
    _docx_add_default_content_type(parts, "wmf", "image/x-wmf")

    doc_root = etree.fromstring(parts["word/document.xml"])
    body = doc_root.find(f"{{{_W_NS}}}body")
    if body is not None:
        nsdecl = (
            f'xmlns:w="{_W_NS}" xmlns:r="{_R_NS}" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        )
        for index, (rel_id, descr) in enumerate(
            (
                (emf_rel, "Logo EMF"),
                (wmf_rel, "Logo WMF"),
                (traversal_rel, "Gambar aman"),
            ),
            start=1,
        ):
            snippet = (
                f'<w:p {nsdecl}><w:r><w:drawing><wp:inline>'
                '<wp:extent cx="100000" cy="50000"/>'
                f'<wp:docPr id="{950 + index}" name="Gambar {index}" descr="{descr}"/>'
                "<a:graphic><a:graphicData "
                'uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                "<pic:nvPicPr><pic:cNvPr id=\"0\" name=\"gambar\"/><pic:cNvPicPr/></pic:nvPicPr>"
                "<pic:blipFill><a:blip "
                f'r:embed="{rel_id}"/>'
                "<a:stretch><a:fillRect/></a:stretch></pic:blipFill>"
                '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100000" cy="50000"/>'
                '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
            )
            node = etree.fromstring(snippet)
            sect_pr = body.find(f"{{{_W_NS}}}sectPr")
            if sect_pr is not None:
                sect_pr.addprevious(node)
            else:
                body.append(node)
    parts["word/document.xml"] = etree.tostring(
        doc_root, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    _docx_write_parts(path, parts)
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
    make_docx_minimal(out_dir / "minimal.docx")
    make_docx_rich(out_dir / "rich.docx")
    media_docx = make_docx_images(out_dir / "images.docx")
    _write(out_dir / "media.docx", media_docx.read_bytes())
    make_docx_media_edge(out_dir / "media-edge.docx")
    make_pdf_text(out_dir / "single.pdf", pages=1)
    make_pdf_text(out_dir / "laporan-ünicode.pdf", pages=1)

    # E2 PDF core fixtures
    make_pdf_long(out_dir / "long.pdf", pages=20)
    make_pdf_long(out_dir / "big.pdf", pages=100)
    make_pdf_multicolumn(out_dir / "two-column.pdf")
    if make_pdf_unicode(out_dir / "unicode.pdf"):
        _write(out_dir / "unicode-ligatures.flag", b"ligatures\n")
    make_pdf_garbled(out_dir / "garbled.pdf")
    make_pdf_rich(out_dir / "rich.pdf")
    make_pdf_mixed(out_dir / "mixed.pdf")
    make_pdf_encrypted(out_dir / "encrypted.pdf")
    make_pdf_light_corrupt(out_dir / "light-corrupt.pdf")
    make_pdf_total_corrupt(out_dir / "corrupt.pdf")

    # E3 PDF tables / pages / images fixtures
    make_pdf_tables(out_dir / "tables.pdf")
    make_pdf_merged_table(out_dir / "merged-table.pdf")
    make_pdf_images(out_dir / "images.pdf")

    # E4 scan & hybrid OCR fixtures
    make_pdf_scan(out_dir / "scan.pdf")
    make_pdf_hybrid(out_dir / "hybrid.pdf")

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
