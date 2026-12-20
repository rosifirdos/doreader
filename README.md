# doreader

Agent Skill + Python CLI untuk membaca, mengekstrak, dan mengubah dokumen **PDF** dan **DOCX**
menjadi teks, tabel, metadata, gambar, dan bundle terstruktur — tanpa menulis skrip ad-hoc.

> Status: **E1 (fondasi)** — struktur repo, kontrak output, `doctor`, deteksi format, dan
> kerangka `SKILL.md` sudah tersedia. Perintah ekstraksi (`read`, `text`, `tables`, …) masih
> mengembalikan error terstruktur (exit 5) sampai epic E2–E7 selesai.

## Quickstart

```bash
# 1. Dependensi inti (PDF + DOCX)
pip install -r requirements.txt

# 2. OCR opsional (PDF hasil scan)
pip install -r requirements-ocr.txt

# 3. Cek lingkungan
python doreader/scripts/doreader.py doctor

# 4. Inspeksi format nyata (magic bytes) + SHA-256
python doreader/scripts/doreader.py inspect laporan.pdf --format json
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
