# doreader

Agent Skill + Python CLI untuk membaca, mengekstrak, dan mengubah dokumen **PDF** dan **DOCX**
menjadi teks, tabel, metadata, gambar, dan bundle terstruktur — tanpa menulis skrip ad-hoc.

> Status: **E4 (PDF scan & OCR)** — untuk PDF sudah aktif: `doctor`, `inspect`, `read`
> (bundle `content.md`, `meta.json`, `tables/`, `manifest.json`, opsional `images/` dan
> `ocr.json`), `text`, `tables` (CSV + `tables.json` + Markdown, deteksi sel gabungan),
> `metadata`, `outline`, `images` (dedupe sha256 + `images.json`), `pages` (render PNG
> `--dpi`), dan `ocr` (RapidOCR default / Tesseract opsional, bahasa `id`/`en`/`id+en`,
> cache `.ocr-cache.json`). Termasuk `--pages`, `--password`, `--ocr auto|force|never`,
> penanda sumber per halaman, auto-repair PDF rusak ringan, deteksi teks garbled,
> `--max-chars`, serta fallback visual `pages`. `batch` (E7) dan perintah DOCX masih
> mengembalikan error terstruktur (exit 5) sampai epic berikutnya selesai.

## Quickstart

```bash
# 1. Dependensi inti (PDF + DOCX)
pip install -r requirements.txt

# 2. OCR opsional (PDF hasil scan)
pip install -r requirements-ocr.txt

# 3. Cek lingkungan
python doreader/scripts/doreader.py doctor

# 4. Inspeksi format nyata (magic bytes) + SHA-256 + struktur PDF
python doreader/scripts/doreader.py inspect laporan.pdf --format json

# 5. Ambil teks, metadata, dan outline PDF
python doreader/scripts/doreader.py text laporan.pdf --pages 1-3 --format json
python doreader/scripts/doreader.py metadata laporan.pdf --format json
python doreader/scripts/doreader.py outline laporan.pdf

# 6. Pipeline lengkap (bundle content.md + meta.json + tables/ + manifest.json)
python doreader/scripts/doreader.py read laporan.pdf --out laporan-out --format json

# 7. Tabel (CSV + tables.json), gambar, dan render halaman PNG
python doreader/scripts/doreader.py tables laporan.pdf --out laporan-out --format json
python doreader/scripts/doreader.py images laporan.pdf --out laporan-out --format json
python doreader/scripts/doreader.py pages laporan.pdf --pages 3 --dpi 150 --out laporan-out/pages

# 8. Scan & OCR lokal (RapidOCR default; tanpa backend -> exit 5 + perintah instalasi)
python doreader/scripts/doreader.py read scan.pdf --out scan-out --ocr auto --lang id+en --format json
python doreader/scripts/doreader.py ocr scan.pdf --pages 1-3 --lang id+en --out scan-out --format json
```

Atau pasang sebagai paket Python agar tersedia perintah `doreader`:

```bash
pip install -e .
doreader doctor --format json
```

## Struktur

```
doreader/                  # folder skill — cukup salin folder ini ke direktori skills agent
├── SKILL.md               # frontmatter + aturan aktivasi + pohon keputusan
├── scripts/
│   ├── doreader.py        # entrypoint: python "<skill>/scripts/doreader.py" ...
│   └── doreader/          # paket Python (cli, result, detect, doctor, util, pdf, docx, ocr, pipeline)
└── references/            # referensi perintah, skema output, resep, OCR, troubleshooting
tests/                     # unit, integration, schema, fixtures
```

## Instalasi skill

Salin folder `doreader/` (bukan seluruh repo) ke direktori skills agent Anda, misalnya
`~/.config/opencode/skills/doreader/`, `~/.claude/skills/doreader/`, atau `~/.agents/skills/doreader/`
— atau level proyek (`.opencode/skills/`, `.claude/skills/`). Muat ulang sesi; skill terdeteksi
dari `name` + `description` tanpa perlu disebut namanya.

## Pengembangan

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

## Lisensi

MIT — lihat `LICENSE`.
