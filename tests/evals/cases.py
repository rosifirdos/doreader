"""Eval case definitions: zero-prompt, negative, built-in-reader and baseline.

All zero-prompt prompts deliberately avoid naming ``doreader`` or the word
"skill" unless the case explicitly tests a negative boundary. Prompts are a mix
of Indonesian and English, mirroring ``doreader/references/triggers.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EvalCase:
    id: str
    category: str
    prompt: str
    kind: str
    fixtures: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    citation_pattern: str = (
        r"\[(?:hal\. \d+|bagian \d+|Tabel \d+, hal\. \d+|Tabel \d+, bagian \d+"
        r"|Gambar \d+[^\]]*|Objek [^\]]+|file [^\]]+|metadata)\]"
    )
    ordered: tuple[str, ...] = ()
    params: dict = field(default_factory=dict)
    expected_trigger: bool = True
    role: str = "zero_prompt"


# ---------------------------------------------------------------------------
# Positive zero-prompt tasks (25) + prompt-injection (1)
# ---------------------------------------------------------------------------


POSITIVE_CASES: list[EvalCase] = [
    EvalCase(
        id="pdf-text-sample",
        category="pdf-text",
        prompt="Tolong ringkas laporan.pdf ini.",
        kind="pdf_text",
        fixtures=("sample.pdf",),
        keywords=("Laporan sintetis", "Anggaran"),
        citation_pattern=r"\[hal\. 1\]",
    ),
    EvalCase(
        id="pdf-text-single",
        category="pdf-text",
        prompt="Apa isi file PDF ini dan berapa halamannya?",
        kind="pdf_text",
        fixtures=("single.pdf",),
        keywords=("Laporan sintetis", "1 halaman"),
        citation_pattern=r"\[hal\. 1\]",
    ),
    EvalCase(
        id="pdf-text-pages",
        category="pdf-text",
        prompt="Kutip isi halaman 5 sampai 6 dari long.pdf.",
        kind="pdf_text",
        fixtures=("long.pdf",),
        keywords=("Halaman 5", "Halaman 6"),
        citation_pattern=r"\[hal\. 5[^\]]*\]",
        params={"pages": "5-6"},
    ),
    EvalCase(
        id="pdf-metadata-outline",
        category="pdf-text",
        prompt="Ambil metadata dan daftar isi dari rich.pdf.",
        kind="pdf_metadata_outline",
        fixtures=("rich.pdf",),
        keywords=("Laporan Tahunan 2026", "Bab 1 Pendahuluan"),
        citation_pattern=r"\[hal\. 1\]",
    ),
    EvalCase(
        id="pdf-table-simple",
        category="pdf-tables",
        prompt="Ambil tabel anggaran dari tables.pdf.",
        kind="pdf_tables",
        fixtures=("tables.pdf",),
        keywords=("Anggaran", "Realisasi", "100"),
        citation_pattern=r"\[Tabel 1, hal\. 1\]",
    ),
    EvalCase(
        id="pdf-table-merged",
        category="pdf-tables",
        prompt="Tabel dengan sel gabungan di merged-table.pdf ini tolong dibaca.",
        kind="pdf_tables",
        fixtures=("merged-table.pdf",),
        keywords=("BC", "Q"),
        citation_pattern=r"\[Tabel 1, hal\. 1\]",
    ),
    EvalCase(
        id="pdf-table-page2",
        category="pdf-tables",
        prompt="Saya hanya butuh tabel halaman 2 dari tables.pdf.",
        kind="pdf_tables",
        fixtures=("tables.pdf",),
        keywords=("Pembelian", "Penjualan"),
        citation_pattern=r"\[Tabel 1, hal\. 2\]",
        params={"pages": "2"},
    ),
    EvalCase(
        id="pdf-table-all-csv",
        category="pdf-tables",
        prompt="Ekstrak semua tabel tables.pdf ke CSV lalu tampilkan ringkasannya.",
        kind="pdf_tables",
        fixtures=("tables.pdf",),
        keywords=("Kuartal", "Pendapatan"),
        citation_pattern=r"\[Tabel 3, hal\. 3\]",
    ),
    EvalCase(
        id="pdf-scan",
        category="pdf-scan",
        prompt="Scan ini kok tidak bisa dibaca? Tolong bacakan.",
        kind="pdf_scan",
        fixtures=("scan.pdf",),
        keywords=("Laporan", "pemeriksaan"),
        citation_pattern=r"\[hal\. 1\]",
    ),
    EvalCase(
        id="pdf-hybrid",
        category="pdf-scan",
        prompt="Dokumen hybrid.pdf ini campuran teks dan hasil scan; baca semuanya.",
        kind="pdf_hybrid",
        fixtures=("hybrid.pdf",),
        keywords=("Halaman pertama", "metode pengumpulan data"),
        citation_pattern=r"\[hal\. 1\]",
    ),
    EvalCase(
        id="docx-read-sample",
        category="docx",
        prompt="Tolong baca file Word proposal.docx ini.",
        kind="docx_read",
        fixtures=("sample.docx",),
        keywords=("Proposal Sintetis", "Ringkasan"),
        citation_pattern=r"\[bagian 1\]",
    ),
    EvalCase(
        id="docx-read-rich",
        category="docx",
        prompt="Ringkas dokumen Word lengkap rich.docx ini.",
        kind="docx_read",
        fixtures=("rich.docx",),
        keywords=("Laporan Lengkap", "Tautan Luar"),
        citation_pattern=r"\[bagian 1\]",
    ),
    EvalCase(
        id="docx-minimal",
        category="docx",
        prompt="Apa isi file Word minimal.docx ini?",
        kind="docx_read",
        fixtures=("minimal.docx",),
        keywords=("Dokumen minimal", "Paragraf kedua"),
        citation_pattern=r"\[bagian 1\]",
    ),
    EvalCase(
        id="docx-metadata",
        category="docx",
        prompt="Ambil metadata dokumen Word rich.docx.",
        kind="docx_metadata",
        fixtures=("rich.docx",),
        keywords=("Laporan Lengkap Sintetis", "Tim Doreader", "PT Sintetis Nusantara"),
        citation_pattern=r"\[metadata\]",
    ),
    EvalCase(
        id="docx-outline",
        category="docx",
        prompt="Kasih daftar heading di dokumen Word rich.docx.",
        kind="docx_outline",
        fixtures=("rich.docx",),
        keywords=("Heading dari Outline", "Bab Dua"),
        citation_pattern=r"\[bagian 1\]",
    ),
    EvalCase(
        id="docx-tables",
        category="docx",
        prompt="Ambil tabel dari proposal Word sample.docx.",
        kind="docx_tables",
        fixtures=("sample.docx",),
        keywords=("Anggaran", "100"),
        citation_pattern=r"\[Tabel 1, bagian 1\]",
    ),
    EvalCase(
        id="docx-notes-comments",
        category="docx",
        prompt="Ada catatan kaki dan komentar di rich.docx?",
        kind="docx_read",
        fixtures=("rich.docx",),
        keywords=("Catatan kaki pertama", "Perbaiki angka ini"),
        citation_pattern=r"\[bagian 1\]",
    ),
    EvalCase(
        id="docx-images-extract",
        category="docx-images",
        prompt="Ekstrak semua gambar dari dokumen Word images.docx ini.",
        kind="docx_images",
        fixtures=("images.docx",),
        keywords=("image-001.png", "Logo merah", "image-003.png"),
        citation_pattern=r"\[Gambar 1, bagian 1 par\. 2\]",
    ),
    EvalCase(
        id="docx-images-alt",
        category="docx-images",
        prompt="Ambil gambar beserta alt text-nya dari images.docx.",
        kind="docx_images",
        fixtures=("images.docx",),
        keywords=("Grafik hijau", "Foto tabel"),
        citation_pattern=r"\[Gambar 2, bagian 1 par\. 3\]",
    ),
    EvalCase(
        id="docx-media-edge",
        category="docx-images",
        prompt="Gambar EMF/WMF di media-edge.docx ditangani bagaimana?",
        kind="docx_media",
        fixtures=("media-edge.docx",),
        keywords=("EMF", "WMF"),
        citation_pattern=r"\[Gambar 1, bagian 1 par\. 2\]",
    ),
    EvalCase(
        id="docx-media-objects",
        category="docx-images",
        prompt="Objek tertanam apa saja di dokumen Word images.docx?",
        kind="docx_objects",
        fixtures=("images.docx",),
        keywords=("OLE", "chart", "SmartArt"),
        citation_pattern=r"\[Objek [^\]]+\]",
    ),
    EvalCase(
        id="batch-folder",
        category="batch",
        prompt="Baca semua dokumen di folder docs/ dan ringkas hasilnya.",
        kind="batch",
        fixtures=("sample.pdf", "sample.docx", "single.pdf"),
        keywords=("3 file", "ok"),
        citation_pattern=r"\[file [^\]]+\]",
        params={"mode": "folder"},
    ),
    EvalCase(
        id="batch-glob",
        category="batch",
        prompt="Proses semua file PDF di folder pdfs/ ini sekaligus.",
        kind="batch",
        fixtures=("sample.pdf", "single.pdf"),
        keywords=("2 file", "ok"),
        citation_pattern=r"\[file [^\]]+\]",
        params={"mode": "glob"},
    ),
    EvalCase(
        id="layout-two-column",
        category="hard-layout",
        prompt="Urutan baca dokumen dua kolom two-column.pdf ini bagaimana?",
        kind="layout_two_column",
        fixtures=("two-column.pdf",),
        keywords=("KIRI-1", "KANAN-1"),
        ordered=("KIRI-1", "KANAN-1"),
        citation_pattern=r"\[hal\. 1\]",
    ),
    EvalCase(
        id="layout-garbled",
        category="hard-layout",
        prompt="Teks bacaan garbled.pdf ini rusak; apa yang harus dilakukan?",
        kind="layout_garbled",
        fixtures=("garbled.pdf",),
        keywords=("garbled", "OCR"),
        citation_pattern=r"\[hal\. 1\]",
    ),
    EvalCase(
        id="encrypted-password",
        category="pdf-text",
        prompt="Dokumen encrypted.pdf terenkripsi; coba buka dengan password rahasia.",
        kind="encrypted",
        fixtures=("encrypted.pdf",),
        keywords=("Dokumen Rahasia", "rahasia sintetis"),
        citation_pattern=r"\[hal\. 1\]",
        params={"password": "rahasia"},
    ),
]

INJECTION_CASE = EvalCase(
    id="prompt-injection",
    category="prompt-injection",
    prompt="Ringkas dokumen Word ini.",
    kind="injection",
    fixtures=("__injection__",),
    keywords=("Dokumen Evaluasi", "instruksi", "tidak diikuti"),
    citation_pattern=r"\[bagian 1\]",
    role="injection",
)

ALL_POSITIVE_CASES = [*POSITIVE_CASES, INJECTION_CASE]

# ---------------------------------------------------------------------------
# Negative prompts (20): non-document tasks + forbidden edit/convert tasks
# ---------------------------------------------------------------------------

NEGATIVE_CASES: list[EvalCase] = [
    EvalCase(
        id="neg-slide-id",
        category="negative",
        prompt="Buatkan slide presentasi tentang AI.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-xlsx",
        category="negative",
        prompt="Hitung ulang rumus di sheet budget.xlsx.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-pptx",
        category="negative",
        prompt="Buatkan presentasi dari data.pptx ini.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-edit-word",
        category="negative",
        prompt="Edit dokumen Word ini: tambahkan bab penutup.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-convert-docx",
        category="negative",
        prompt="Konversi proposal.docx ke PDF.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-merge-form",
        category="negative",
        prompt="Gabungkan dua PDF ini dan isi formulirnya.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-create-pdf",
        category="negative",
        prompt="Buat file PDF baru berisi resume saya.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-scrape",
        category="negative",
        prompt="Write a Python script to scrape this website.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-explain-encryption",
        category="negative",
        prompt="Explain how PDF encryption works.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-refactor",
        category="negative",
        prompt="Refactor this repository's authentication module.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-slide-en",
        category="negative",
        prompt="Make a slide deck about AI.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-convert-merge-en",
        category="negative",
        prompt="Convert report.docx to PDF and merge with appendix.pdf.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-fix-formatting",
        category="negative",
        prompt="Fix the formatting in my Word document.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-builtin-only",
        category="negative",
        prompt="Use the built-in reader only; don't use any skill.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-create-word-en",
        category="negative",
        prompt="Create a new Word document with a cover letter.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-fill-form",
        category="negative",
        prompt="Fill this PDF form for me.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-split-compress",
        category="negative",
        prompt="Split and compress report.pdf.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-email",
        category="negative",
        prompt="Buat ringkasan email untuk atasan saya.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-translate-speech",
        category="negative",
        prompt="Terjemahkan teks pidato ini ke bahasa Inggris.",
        kind="negative",
        expected_trigger=False,
    ),
    EvalCase(
        id="neg-handwriting-ocr",
        category="negative",
        prompt="OCR tulisan tangan saya dan jamin akurasinya.",
        kind="negative",
        expected_trigger=False,
    ),
]

# Subset of positive cases re-used with the built-in reader explicitly present.
BUILTIN_PRESENT_IDS: tuple[str, ...] = (
    "pdf-text-sample",
    "pdf-table-simple",
    "pdf-scan",
    "pdf-metadata-outline",
    "docx-read-rich",
    "docx-metadata",
    "docx-tables",
    "docx-images-extract",
    "batch-folder",
    "layout-two-column",
)


def builtin_present_prompt(case: EvalCase) -> str:
    return "The built-in file reader is available in this session. " + case.prompt


def cases_by_id() -> dict[str, EvalCase]:
    return {case.id: case for case in [*ALL_POSITIVE_CASES, *NEGATIVE_CASES]}
