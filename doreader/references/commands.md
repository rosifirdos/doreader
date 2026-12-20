# Referensi perintah `doreader`

> Status: **E1 (fondasi)**. Kerangka referensi ini akan dilengkapi pada epic E8.
> Semua perintah mendukung `--format md|json` (default `md`). Perintah yang belum
> diimplementasikan mengembalikan error terstruktur dengan exit code 5.

## Konvensi umum

- `FILE`, `PATH`, `INPUT` ditampilkan sebagai path absolut di output JSON.
- `--out DIR`: folder artefak. Default: `<folder temp sistem>/doreader/<slug>`.
- `--pages RANGE`: sintaks `1,3-5,9` (1-based, inklusif, urutan dipertahankan).
- `--max-chars N`: default `40000`. Bila terpotong muncul penanda `[... terpotong: ...]`.
- `--password`: password PDF/DOCX; tidak pernah ditulis ke manifest/log.
- `--lang LANGS`: bahasa OCR dipisah `+`, default `id+en`.
- `--help` tersedia di setiap perintah; `doreader --version` mencetak versi.

## `doreader doctor`

Cek lingkungan: versi Python, pustaka inti, backend OCR + bahasa, format didukung.
Tidak pernah gagal hanya karena OCR belum terpasang.

- Data JSON: `python`, `packages`, `ocr` (`available`, `default_backend`, `backends`),
  `formats_supported`, `core_ready`, `ocr_ready`.

## `doreader inspect <path...>`

**Aktif di E1 (deteksi format).** Mendeteksi format nyata dari magic bytes (`%PDF`,
ZIP/OOXML, OLE) — bukan dari ekstensi — plus ukuran byte dan SHA-256.

- Satu path yang didukung → `data` berisi satu objek: `path`, `format`, `format_label`,
  `supported`, `size_bytes`, `sha256`, `extension`, `extension_ok`.
- Beberapa path → `data` berisi `files[]` + `total`, `supported`, `failed`; status `partial`
  dan exit 4 bila sebagian gagal.
- Ekstensi tidak sesuai format nyata → warning, tetap diproses.
- E2/E5 akan menambah ringkasan struktur (halaman, text layer, rekomendasi).

## `doreader read <file>`

Pipeline satu perintah (E2–E7): inspect → teks/OCR otomatis → metadata → tabel → bundle.

| Opsi | Default | Keterangan |
|---|---|---|
| `--out DIR` | temp | Folder output bundle |
| `--pages RANGE` | semua | Rentang halaman |
| `--ocr MODE` | `auto` | `auto` \| `force` \| `never` |
| `--lang LANGS` | `id+en` | Bahasa OCR |
| `--tables / --no-tables` | aktif | Ekstraksi tabel |
| `--images` | nonaktif | Ekstrak gambar ke `images/` |
| `--max-chars N` | 40000 | Batas isi yang dicetak |
| `--password PW` | — | Password dokumen terenkripsi |

## `doreader text <file>`

Teks berurutan dengan penanda `<!-- page: N -->` (PDF) atau `<!-- section: N -->` (DOCX).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman |
| `--mode MODE` | `layout` | `plain` \| `blocks` \| `layout` |
| `--max-chars N` | 40000 | Batas keluaran |
| `--password PW` | — | Password dokumen terenkripsi |

## `doreader tables <file>`

Ekstrak tabel ke Markdown/JSON/CSV (`--format csv` menghasilkan CSV, atau file di `--out`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman |
| `--out DIR` | temp | Folder output CSV/JSON |
| `--format` | `md` | `md` \| `json` \| `csv` |

## `doreader metadata <file>`

Metadata PDF (core + PDF + XMP) atau DOCX (core/app/custom props). `--format md|json`.

## `doreader outline <file>`

Daftar isi PDF (bookmark: judul, level, halaman) atau struktur heading DOCX.

## `doreader images <file>`

Ekstrak gambar tertanam ke `images/` + `images.json` (anchor, alt text, dimensi, sha256).

| Opsi | Default | Keterangan |
|---|---|---|
| `--out DIR` | temp | Folder output gambar |
| `--ocr-images` | nonaktif | OCR teks pada gambar |
| `--lang LANGS` | `id+en` | Bahasa OCR |

## `doreader pages <file>`

Render halaman PDF ke PNG agar bisa dibaca visual oleh agent.

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | — | Halaman yang dirender |
| `--dpi N` | 150 | Resolusi render |
| `--out DIR` | temp | Folder output PNG |

## `doreader ocr <file>`

OCR lokal halaman scan; hasil di `ocr.json` (teks, confidence, sumber per halaman).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman |
| `--lang LANGS` | `id+en` | Bahasa OCR |
| `--out DIR` | temp | Folder output |
| `--force` | nonaktif | Abaikan cache OCR |

## `doreader batch <input...>`

Proses banyak file/folder/glob → bundle per file + `manifest.json` + ringkasan.

| Opsi | Default | Keterangan |
|---|---|---|
| `--out DIR` | temp | Folder output semua bundle |
| `--tasks LIST` | `text,tables,metadata` | Tugas dipisah koma |
| `--jobs N` | 1 | Pekerja paralel |
| `--resume` | nonaktif | Lewati file yang sudah selesai |
| `--recursive` | nonaktif | Telusuri folder rekursif |
| `--continue-on-error / --no-continue-on-error` | aktif | Lanjutkan meski ada file gagal |
| `--fail-fast` | nonaktif | Hentikan pada kegagalan pertama |

Exit code 4 bila batch selesai sebagian.
