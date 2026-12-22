# Changelog

Semua perubahan penting pada proyek ini didokumentasikan di file ini.

Format mengikuti [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) dan proyek ini
mematuhi [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-22

Rilis stabil pertama `doreader`: Agent Skill + CLI untuk membaca PDF dan DOCX secara lokal,
offline, deterministik, dan tanpa skrip ad-hoc.

### Added

- **Agent Skill & aktivasi otomatis**
  - `doreader/SKILL.md` sesuai spesifikasi Agent Skills: frontmatter `name`, `description`
    bilingual ID/EN (≤ 1024 karakter, berorientasi maksud pengguna), `license`, `metadata`.
  - Blok "Aturan aktivasi" dan pohon keputusan: `doreader` menjadi jalur pertama untuk tugas
    PDF/DOCX, termasuk saat pengguna tidak menyebut nama skill.
  - Referensi progresif: `commands.md`, `output-schema.md`, `pdf-recipes.md`,
    `docx-recipes.md`, `ocr-guide.md`, `triggers.md`, `troubleshooting.md`.
  - Skrip instalasi `scripts/install.py` (`--agent`, `--scope`, `--target`, `--mode copy|link`,
    `--force`, `--dry-run`, `--check`, `--json`) + validasi frontmatter.
  - Template penguatan opsional `assets/agents-snippet.md` untuk `AGENTS.md`/`CLAUDE.md`.
- **Fondasi CLI & kontrak output**
  - Subcommand `doctor`, `inspect`, `read`, `text`, `tables`, `metadata`, `outline`, `images`,
    `pages`, `ocr`, `batch`; `--version`; `--format md|json` (plus `csv` untuk `tables`).
  - Envelope JSON dengan `schema_version: "1.0"`, status `ok|partial|error`, `source`,
    `data`, `warnings`, `next`, `error`; exit code baku 0–5.
  - Error terstruktur dengan `hint`/`next`, stdout hanya data, log ke stderr, paksa UTF-8 di
    Windows.
  - Utilitas slug deterministik, SHA-256, sanitasi path, normalisasi Unicode/ligatur,
    seleksi halaman (`--pages 1,3-5`), dan batas keluaran `--max-chars` (default 40.000).
- **PDF**
  - `inspect`: deteksi format dari magic bytes, halaman, enkripsi, text layer per halaman
    (`full`/`partial`/`none`), halaman tanpa teks, outline, ringkasan metadata, rekomendasi,
    heuristik teks garbled.
  - `text`: urutan baca multi-kolom (XY-cut), mode `plain|blocks|layout`, penanda
    `<!-- page: N -->`, dukungan `--password`, auto-repair PDF rusak ringan.
  - `metadata` (Info + XMP) dan `outline` (bookmark).
  - `tables`: ekstraksi pdfplumber ke CSV + `tables.json` + Markdown, deteksi sel gabungan,
    warning struktur tidak pasti, saran `pages` bila tidak ada tabel.
  - `pages`: render halaman ke PNG dengan `--dpi` (default 150).
  - `images`: ekstraksi gambar tertanam dengan dedupe SHA-256 dan manifest.
  - `ocr`: backend RapidOCR (default) dan Tesseract (opsional), bahasa `id`/`en`/`id+en`,
    `ocr.json` berisi confidence per halaman, cache `.ocr-cache.json` berbasis SHA-256.
  - `read --ocr auto|force|never`: penggabungan text layer dan hasil OCR dengan penanda sumber.
- **DOCX**
  - `inspect`: validasi OOXML, hitungan section/paragraf/tabel/gambar/header-footer/catatan/
    komentar, metadata, error terstruktur untuk `.doc` legacy/terenkripsi/rusak/non-DOCX.
  - `text`: penelusuran body berurutan, heading Markdown, daftar bertingkat, hyperlink, tebal/
    miring, text box, page break, tracked changes (`--tracked-changes final|all`).
  - `tables`: CSV + JSON, sel gabungan (`gridSpan`/`vMerge`), deteksi header (`tblHeader`),
    anchor posisi, tabel bersarang.
  - Header/footer per section (default/first/even, linked-to-previous, placeholder field
    `{{PAGE}}`/`{{NUMPAGES}}`), footnote/endnote, komentar (author, tanggal, teks, anchor).
  - `metadata` (core, app, custom properties) dan `outline` (heading).
  - `images`: ekstraksi `word/media` dengan nama deterministik, dedupe SHA-256, anchor + alt
    text, `--ocr-images` opsional, penandaan OLE/chart/SmartArt tanpa eksekusi, warning
    EMF/WMF.
- **Pipeline, bundle, dan batch**
  - `read` menghasilkan bundle `manifest.json`, `meta.json`, `content.md`, `tables/`,
    opsional `images/` dan `ocr.json`/`.ocr-cache.json`.
  - `batch`: path/folder/glob (`--recursive`), deteksi format via isi file, file tak didukung
    `skipped`, `--tasks text,tables,metadata,images,ocr`, slug unik (`-2`, `-3`, …),
    `--jobs N`, `--resume`, `--continue-on-error`/`--fail-fast`, manifest terstruktur, exit 4
    bila sebagian gagal.
- **Dokumentasi & rilis**
  - README dengan masalah/solusi, fitur, kompatibilitas agent, quickstart 3 langkah, contoh
    output, dan cheatsheet.
  - `CHANGELOG.md`, `CONTRIBUTING.md`, `LICENSE` (MIT), dan test dokumentasi yang menjalankan
    contoh perintah di README dan `SKILL.md`.
  - Suite pengujian: unit, integration, golden, JSON Schema, security, fixtures sintetis,
    CI matrix 3 OS × Python 3.10–3.13, serta eval aktivasi otomatis (zero-prompt/negatif) dan
    benchmark NFR.

### Changed

- Versi paket, CLI, `SKILL.md`, dan metadata rilis dinaikkan ke `1.0.0`.
- Dokumentasi skill dibersihkan dari referensi internal pengembangan agar folder `doreader/`
  siap disalin atau diarsipkan sebagai rilis mandiri.

### Security

- Konten dokumen selalu diperlakukan sebagai data tidak tepercaya, bukan instruksi.
- Password hanya diterima lewat `--password` dan tidak pernah ditulis ke manifest/log.
- Nama file keluaran disanitasi; ekstraksi dibatasi agar tidak menulis di luar `--out` dan
  terlindung dari path traversal/zip bomb; objek tertanam tidak dieksekusi.
- Tidak ada akses jaringan atau telemetry setelah instalasi.

[Unreleased]: https://github.com/rosifirdos/doreader/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/rosifirdos/doreader/releases/tag/v1.0.0
