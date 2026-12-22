# doreader

Agent Skill + Python CLI untuk membaca, mengekstrak, dan mengubah dokumen **PDF** dan **DOCX**
menjadi teks, tabel, metadata, gambar, dan bundle terstruktur — tanpa menulis skrip ad-hoc.

> Status: **E9 (pengujian, QA & evaluasi agent)** — semua perintah, aktivasi otomatis dari
> `description`, instalasi (`scripts/install.py`), referensi pemicu, serta QA lengkap: fixture
> sintetis, unit/integration/golden/schema/security tests, CI matrix 3 OS × Python 3.10–3.13,
> coverage modul inti ≥80%, eval agent tersimpan (`tests/evals/reports/`: success rate 100%,
> zero-prompt auto-activation 100%, false positive 0%, 0 skrip ad-hoc, prompt injection
> dilaporkan sebagai konten), dan laporan benchmark NFR-02/NFR-07. PDF: `doctor`,
> `inspect`, `read` (bundle `content.md`, `meta.json`, `tables/`, `manifest.json`, opsional
> `images/` dan `ocr.json`), `text`, `tables` (CSV + `tables.json` + Markdown, deteksi sel
> gabungan), `metadata`, `outline`, `images` (dedupe sha256 + `images.json`), `pages` (render
> PNG `--dpi`), `ocr` (RapidOCR default / Tesseract opsional, bahasa `id`/`en`/`id+en`, cache
> `.ocr-cache.json`), dan `batch`. DOCX: `inspect` (validasi OOXML, hitungan section/paragraf/
> tabel/gambar/header-footer/footnote/endnote/komentar, metadata), `read` (bundle dengan
> penanda section/header/footer, tabel, catatan, komentar; `--images` + `--ocr-images`),
> `text` (heading, daftar bertingkat, hyperlink, bold/italic, text box, page break,
> `--tracked-changes final|all`), `tables` (CSV + JSON, sel gabungan, `tblHeader`, anchor,
> tabel bersarang), `metadata` (core + app + custom), `outline`, `images` (dedupe sha256,
> anchor + alt, `--ocr-images`, penandaan OLE/chart/SmartArt tanpa eksekusi, warning EMF/WMF),
> dan `batch`. Termasuk `--pages`/`--password` (PDF), `--ocr auto|force|never`, auto-repair PDF
> rusak ringan, deteksi teks garbled, `--max-chars`, fallback visual `pages`, error terstruktur
> exit 3 untuk `.doc` legacy/terenkripsi/rusak/non-DOCX, serta `batch` untuk banyak file/folder/
> glob → bundle per slug + `manifest.json` terurut (`--tasks`, `--jobs N`, `--resume`,
> `--recursive`, `--fail-fast`, exit 4 bila sebagian gagal). `pages`/`ocr` khusus PDF (exit 5
> pada DOCX).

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

# 9. DOCX: inspeksi, isi lengkap, tabel, gambar, metadata, heading, tracked changes
python doreader/scripts/doreader.py inspect proposal.docx --format json
python doreader/scripts/doreader.py read proposal.docx --out proposal-out --format json
python doreader/scripts/doreader.py read proposal.docx --images --out proposal-out --format json
python doreader/scripts/doreader.py images proposal.docx --out proposal-out --format json
python doreader/scripts/doreader.py tables proposal.docx --out proposal-out --format csv
python doreader/scripts/doreader.py metadata proposal.docx --format json
python doreader/scripts/doreader.py outline proposal.docx --format json
python doreader/scripts/doreader.py text proposal.docx --tracked-changes all --format md

# 10. Banyak file/folder/glob → bundle per file + manifest (resume & paralel)
python doreader/scripts/doreader.py batch ./docs --recursive --out ./out/batch --tasks text,tables,metadata --jobs 4 --format json
python doreader/scripts/doreader.py batch ./docs --recursive --out ./out/batch --resume --format json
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
│   ├── install.py         # pasang skill ke direktori skills agent + validasi frontmatter
│   └── doreader/          # paket Python (cli, result, detect, doctor, util, pdf, docx, ocr, pipeline)
├── references/            # referensi perintah, skema output, resep, OCR, pemicu, troubleshooting
└── assets/agents-snippet.md  # template opsional routing untuk AGENTS.md/CLAUDE.md
tests/                     # unit, integration, schema, security, golden, fixtures, evals
├── evals/                 # eval suite agent + laporan/transkrip + benchmark
└── golden/                # golden output (content.md, tabel CSV, JSON ternormalisasi)
```

## Instalasi skill

Skill `doreader` adalah Agent Skill (spesifikasi [Agent Skills](https://agentskills.io/specification)).
Agent yang mendukung Agent Skills (OpenCode, Claude Code, dan sejenisnya) memindai direktori
skills dan memuat `name` + `description` otomatis — pengguna tidak perlu menyebut nama skill.

### Cara cepat (skrip install)

```bash
# OpenCode, global (~/.config/opencode/skills/doreader/)
python doreader/scripts/install.py --agent opencode

# Claude Code, level proyek (.claude/skills/doreader/)
python doreader/scripts/install.py --agent claude --scope project

# Semua agent yang didukung di level proyek (opencode, claude, agents)
python doreader/scripts/install.py --agent all --scope project

# Direktori skills kustom -> <DIR>/doreader/
python doreader/scripts/install.py --target "D:/skills"

# Verifikasi lokasi instalasi + validitas frontmatter SKILL.md (semua agent)
python doreader/scripts/install.py --check
```

Opsi lain: `--mode link` (symlink; butuh izin OS), `--force` (timpa instalasi lama),
`--dry-run`, `--json`. Skrip tidak membutuhkan dependensi tambahan dan hanya menulis ke
direktori skills tujuan. Detail opsi ada di `doreader/references/commands.md`.

### Cara manual

Salin folder `doreader/` (bukan seluruh repo) ke salah satu direktori yang dipindai agent:

| Agent | Global | Proyek |
|---|---|---|
| OpenCode | `~/.config/opencode/skills/doreader/` | `.opencode/skills/doreader/` |
| Claude Code | `~/.claude/skills/doreader/` | `.claude/skills/doreader/` |
| Generik (`~/.agents`) | `~/.agents/skills/doreader/` | `.agents/skills/doreader/` |

```bash
# bash / zsh
cp -r doreader ~/.config/opencode/skills/doreader
# symlink (opsional)
ln -s "$(pwd)/doreader" ~/.config/opencode/skills/doreader
```

```powershell
# PowerShell
Copy-Item -Recurse -Force "doreader" "$HOME\.claude\skills\doreader"
# symlink (opsional; butuh Developer Mode/admin)
New-Item -ItemType SymbolicLink -Path "$HOME\.claude\skills\doreader" -Target (Resolve-Path "doreader")
```

### Verifikasi setelah instalasi

1. Muat ulang / buka sesi baru agent agar metadata skill terbaca.
2. Uji tanpa menyebut nama skill, misalnya: "Tolong ringkas `laporan.pdf` ini." atau
   "Apa isi file Word ini?" — agent seharusnya memuat skill lalu memanggil `doreader`.
3. Pastikan `SKILL.md` valid (frontmatter `name`, `description`) dengan
   `python doreader/scripts/install.py --check`.
4. Bila skill tetap tidak terpicu atau agent tidak mendukung Agent Skills, salin
   `doreader/assets/agents-snippet.md` ke `AGENTS.md` / `CLAUDE.md` proyek, atau lihat
   `doreader/references/troubleshooting.md`. Daftar pemicu positif/negatif ada di
   `doreader/references/triggers.md`.

## Pengembangan

```bash
pip install -e ".[dev]"
pytest
ruff check .

# Coverage modul ekstraksi inti (≥80%; config di .coveragerc, patch subprocess)
coverage run -m pytest && coverage combine && coverage report

# Regenerasi laporan eval agent + benchmark (tersimpan di tests/evals/reports/)
python tests/evals/runner.py
python tests/evals/benchmark.py
```

## Lisensi

MIT — lihat `LICENSE`.
