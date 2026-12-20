# doreader

Agent Skill + Python CLI untuk membaca, mengekstrak, dan mengubah dokumen **PDF** dan **DOCX**
menjadi teks, tabel, metadata, gambar, dan bundle terstruktur — tanpa menulis skrip ad-hoc.

> Status: **E2 (PDF core)** — `doctor`, `inspect` (deteksi format + struktur PDF), `text`,
> `metadata`, dan `outline` untuk PDF sudah aktif (termasuk `--pages`, `--password`,
> auto-repair PDF rusak ringan, deteksi teks garbled, dan `--max-chars`). Perintah lain
> (`read`, `tables`, `images`, `pages`, `ocr`, `batch`) serta `text`/`metadata`/`outline` untuk
> DOCX masih mengembalikan error terstruktur (exit 5) sampai epic berikutnya selesai.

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
