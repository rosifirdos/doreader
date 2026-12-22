# doreader

**Agent Skill + CLI Python untuk membaca PDF & DOCX** — teks, tabel, metadata, gambar, catatan
kaki, komentar, header/footer, dan hasil scan (OCR) menjadi Markdown/JSON/CSV yang terstruktur.
Agent cukup memanggil perintah `doreader`; tidak perlu menulis skrip ekstraksi ad-hoc.

Versi **1.0.0** · Spesifikasi [Agent Skills](https://agentskills.io/specification) ·
Spesifikasi produk: [PRD.md](PRD.md) · Lisensi: [MIT](LICENSE)

## Masalah & solusi

| Masalah | Solusi `doreader` |
|---|---|
| Alat baca bawaan agent gagal pada PDF dengan layout sulit, multi-kolom, teks garbled, terenkripsi, atau hasil scan | `inspect` mendeteksi format nyata dan kondisi text layer; `text` mempertahankan urutan baca; `ocr` lokal (RapidOCR/Tesseract opsional) menangani scan; `pages` merender PNG untuk dibaca visual |
| Agent tidak bisa membuka DOCX langsung sehingga menulis kode `python-docx`/`zipfile` ad-hoc | Ekstraksi OOXML native: heading, daftar, tabel (sel gabungan), header/footer, catatan kaki, komentar, tracked changes, gambar, metadata |
| Tabel, metadata, outline, atau rentang halaman tidak punya cara standar | Subcommand khusus (`tables`, `metadata`, `outline`, `images`, `pages`, `text --pages`) dengan output JSON/Markdown/CSV ber-skema |
| Banyak file diproses manual dengan hasil tidak konsisten | `batch` memproses file/folder/glob sekaligus → bundle per file + `manifest.json`, paralel, dan `--resume` |
| Skill tidak terpicu karena pengguna tidak menyebut nama alat | `description` bilingual ID/EN di `SKILL.md` memicu skill otomatis dari maksud pengguna (zero-prompt); penguatan opsional lewat snippet `AGENTS.md`/`CLAUDE.md` |

Semua berjalan **lokal dan offline** setelah instalasi, deterministik, dan menulis hanya ke folder
output (`--out` atau folder temp sistem).

## Fitur

- **PDF**: `doctor`, `inspect` (format nyata, halaman, enkripsi, klasifikasi text layer per
  halaman, garbled, rekomendasi), `read` (bundle `content.md`, `meta.json`, `tables/`,
  `manifest.json`, opsional `images/` dan `ocr.json`), `text` (mode `plain|blocks|layout`,
  normalisasi Unicode, multi-kolom), `tables` (CSV + `tables.json` + Markdown, deteksi sel
  gabungan), `metadata` (core + PDF + XMP), `outline`, `images` (dedupe SHA-256),
  `pages` (render PNG `--dpi`), `ocr` (RapidOCR default, Tesseract opsional, bahasa `id`/`en`,
  cache `.ocr-cache.json`).
- **DOCX**: `inspect` (validasi OOXML, hitungan section/paragraf/tabel/gambar/header-footer/
  catatan/komentar), `read` (heading, daftar, tabel, header/footer, footnote/endnote, komentar,
  `--images` + `--ocr-images`), `text` (hyperlink, bold/italic, text box, page break,
  `--tracked-changes final|all`), `tables`, `metadata` (core + app + custom), `outline`, `images`
  (anchor + alt text, penandaan OLE/chart/SmartArt tanpa eksekusi).
- **Batch & pipeline**: banyak path/folder/glob (`--recursive`), `--tasks
  text,tables,metadata,images,ocr`, `--jobs N`, `--resume`, `--fail-fast`, manifest terstruktur,
  exit code 4 bila sebagian gagal.
- **Kontrak output**: envelope JSON ber-`schema_version` untuk semua perintah, stdout hanya data,
  log ke stderr, error terstruktur dengan `hint`/`next`, batas output `--max-chars` (default
  40.000 karakter).
- **Aktivasi otomatis**: `SKILL.md` + `references/` (progressive disclosure) dan skrip
  `scripts/install.py` untuk memasang skill ke direktori yang dipindai agent.
- **Keamanan**: dokumen diperlakukan sebagai data tidak tepercaya, password tidak pernah ditulis
  ke manifest/log, path keluaran disanitasi, tanpa eksekusi makro/objek tertanam.

## Kompatibilitas agent

| Agent | Dukungan aktivasi otomatis | Direktori instalasi (global / proyek) |
|---|---|---|
| OpenCode | Agent Skills (`name` + `description`) | `~/.config/opencode/skills/doreader/` / `.opencode/skills/doreader/` |
| Claude Code | Agent Skills (`name` + `description`) | `~/.claude/skills/doreader/` / `.claude/skills/doreader/` |
| Agent generik (`~/.agents`) | Agent Skills / snippet routing | `~/.agents/skills/doreader/` / `.agents/skills/doreader/` |
| Agent shell lain | Via snippet `AGENTS.md`/`CLAUDE.md` (tanpa discovery skill) | Salin folder `doreader/` + `assets/agents-snippet.md` |

- Python ≥ 3.10 di Windows 10/11, macOS, dan Linux (path dengan spasi/Unicode didukung, output
  UTF-8).
- Kebutuhan inti: PyMuPDF, pdfplumber, python-docx, Pillow. OCR opsional: `rapidocr-onnxruntime`
  (pip-only, offline); Tesseract dipakai bila terpasang.
- **Bukan untuk**: membuat/mengedit/mengonversi dokumen, format `.xlsx`/`.pptx`/`.doc` legacy.
  Untuk `.doc`, simpan ulang sebagai `.docx` terlebih dahulu.

## Quickstart (3 langkah)

**1. Pasang dependensi dan skill** (OCR opsional: `pip install -r requirements-ocr.txt`):

```bash
pip install -r requirements.txt
python doreader/scripts/install.py --agent opencode
```

**2. Cek lingkungan** (Python, pustaka inti, backend OCR, format):

```bash
python doreader/scripts/doreader.py doctor
```

**3. Baca dokumen** menjadi bundle terstruktur:

```bash
python doreader/scripts/doreader.py read laporan.pdf --out laporan-out --tables --format json
```

Setelah `pip install -e .` Anda dapat memakai perintah singkat `doreader` sebagai pengganti
`python doreader/scripts/doreader.py`. Instalasi manual cukup menyalin folder `doreader/` ke
direktori skills agent (lihat tabel di atas). Verifikasi instalasi:

```bash
python doreader/scripts/install.py --agent opencode --check
```

## Contoh output

`read laporan.pdf --out laporan-out --tables --format json` menulis bundle lengkap dan mencetak
envelope JSON (diringkas di sini; stdout asli satu baris):

```json
{
  "schema_version": "1.0",
  "command": "read",
  "status": "ok",
  "source": {
    "path": "/docs/laporan.pdf",
    "format": "pdf",
    "size_bytes": 13500,
    "sha256": "b8fe7e3c..."
  },
  "data": {
    "format": "pdf",
    "bundle_dir": "/docs/laporan-out",
    "pages": 3,
    "counts": { "pages": 3, "tables": 3, "images": 0 },
    "truncated": false,
    "text": "[... isi content.md, dibatasi --max-chars ...]"
  },
  "warnings": [],
  "next": []
}
```

Struktur bundle di disk dan potongan `content.md`:

```text
laporan-out/
├── manifest.json
├── meta.json
├── content.md
├── tables/
│   ├── tables.json
│   ├── table-001.csv
│   ├── table-002.csv
│   └── table-003.csv
└── images/            # hanya bila --images (PDF/DOCX)
```

```markdown
<!-- page: 1 -->
Laporan tabel sintetis halaman 1.
Item
Anggaran
Realisasi

[Tabel 1 → tables/table-001.csv]
<!-- /page -->
```

Untuk DOCX, `content.md` memuat penanda `<!-- section: N -->`, header/footer per section,
heading Markdown, daftar, `Footnote [^1]`, komentar, dan rujukan gambar inline
`![alt](images/image-001.png)` bila `--images`.

## Cheatsheet perintah

Semua perintah mendukung `--format md|json`; path di output JSON selalu absolut. Ganti nama file
contoh dengan dokumen Anda sendiri (`laporan.pdf`, `kontrak.pdf`, `gambar.pdf`, `scan.pdf`,
`proposal.docx`, `rahasia.pdf`, dan folder `./invoices`).

```bash
# Lingkungan
python doreader/scripts/doreader.py doctor --format json

# PDF
python doreader/scripts/doreader.py inspect laporan.pdf --format json
python doreader/scripts/doreader.py read laporan.pdf --out laporan-out --tables --format json
python doreader/scripts/doreader.py text laporan.pdf --pages 1-2 --format md
python doreader/scripts/doreader.py tables laporan.pdf --out laporan-out --format csv
python doreader/scripts/doreader.py metadata laporan.pdf --format json
python doreader/scripts/doreader.py outline kontrak.pdf
python doreader/scripts/doreader.py images gambar.pdf --out gambar-out --format json
python doreader/scripts/doreader.py pages kontrak.pdf --pages 1 --dpi 150 --out kontrak-out/pages
python doreader/scripts/doreader.py read scan.pdf --pages 1 --out scan-out --ocr auto --lang id+en --format json
python doreader/scripts/doreader.py ocr scan.pdf --pages 1 --lang id+en --out scan-out --format json
python doreader/scripts/doreader.py text rahasia.pdf --password "PASSWORD_ANDA" --format json

# DOCX
python doreader/scripts/doreader.py inspect proposal.docx --format json
python doreader/scripts/doreader.py read proposal.docx --out proposal-out --images --format json
python doreader/scripts/doreader.py text proposal.docx --tracked-changes all --format md
python doreader/scripts/doreader.py tables proposal.docx --out proposal-out --format csv
python doreader/scripts/doreader.py metadata proposal.docx --format json
python doreader/scripts/doreader.py outline proposal.docx --format json
python doreader/scripts/doreader.py images proposal.docx --out proposal-out --format json

# Batch
python doreader/scripts/doreader.py batch ./invoices --out invoices-out --tasks text,tables,metadata --jobs 4 --format json
python doreader/scripts/doreader.py batch ./invoices --out invoices-out --resume --format json
```

Referensi lengkap opsi, skema output, resep PDF/DOCX, panduan OCR, pemicu aktivasi, dan
troubleshooting ada di [`doreader/references/`](doreader/references/) dan
[`doreader/SKILL.md`](doreader/SKILL.md).

## Pengembangan & kontribusi

Lihat [CONTRIBUTING.md](CONTRIBUTING.md) untuk menyiapkan lingkungan pengembangan, menjalankan
lint/test (termasuk test dokumentasi), regenerasi fixture, dan proses rilis. Ringkasan perubahan
per versi ada di [CHANGELOG.md](CHANGELOG.md).

## Lisensi

MIT — lihat [LICENSE](LICENSE).
