# Referensi perintah `doreader`

> Status: **E2 (PDF core)**. Aktif untuk PDF: `doctor`, `inspect`, `text`, `metadata`, `outline`.
> Perintah lain (dan `text`/`metadata`/`outline` untuk DOCX) mengembalikan error terstruktur
> dengan exit code 5. Kerangka referensi ini akan dilengkapi pada epic E8.
> Semua perintah mendukung `--format md|json` (default `md`).

## Konvensi umum

- `FILE`, `PATH`, `INPUT` ditampilkan sebagai path absolut di output JSON.
- `--out DIR`: folder artefak. Default: `<folder temp sistem>/doreader/<slug>`.
- `--pages RANGE`: sintaks `1,3-5,9` (1-based, inklusif, urutan dipertahankan; duplikat
  dihapus, kemunculan pertama dipertahankan). Di luar jangkauan/sintaks salah → exit 2.
- `--max-chars N`: default `40000` (minimal 1). Bila terpotong muncul penanda
  `[... terpotong: ...]` beserta perintah lanjutan `--pages …`.
- `--password`: password PDF/DOCX; tidak pernah ditulis ke manifest/log.
- `--lang LANGS`: bahasa OCR dipisah `+`, default `id+en`.
- `--help` tersedia di setiap perintah; `doreader --version` mencetak versi.

## `doreader doctor`

Cek lingkungan: versi Python, pustaka inti, backend OCR + bahasa, format didukung.
Tidak pernah gagal hanya karena OCR belum terpasang.

- Data JSON: `python`, `packages`, `ocr` (`available`, `default_backend`, `backends`),
  `formats_supported`, `core_ready`, `ocr_ready`.

## `doreader inspect <path...>`

**Aktif di E1/E2.** Mendeteksi format nyata dari magic bytes (`%PDF`, ZIP/OOXML, OLE) — bukan
dari ekstensi — plus ukuran byte dan SHA-256. Untuk PDF, menambah ringkasan struktur:

| Field PDF | Keterangan |
|---|---|
| `pages` | Jumlah halaman |
| `encrypted`, `locked` | Status enkripsi; `locked: true` bila butuh `--password` |
| `repaired` | `true` bila PDF rusak ringan dipulihkan otomatis |
| `pdf_version` | Versi PDF (mis. `"1.7"`) |
| `text_layer` | Dokumen: `full` \| `partial` \| `none` (null bila terkunci) |
| `text_layer_pages` | Per halaman: `{page, text_layer, chars}` |
| `pages_without_text` | Daftar halaman `none` (1-based) |
| `pages_partial_text` | Daftar halaman `partial` |
| `has_outline`, `outline_count` | Ada/tidak bookmark + jumlahnya |
| `garbled` | `true` bila heuristik mendeteksi teks rusak |
| `metadata` | Ringkasan: `title`, `author`, `subject`, `keywords`, `creator`, `producer`, `created`, `modified` |
| `recommended` | `read` \| `ocr` \| `password` |

- Opsi: `--password PW` (PDF terenkripsi), `--format md|json`.
- PDF terenkripsi tanpa password → status `ok`, exit 0, `locked: true`, `recommended: "password"`,
  warning + `next` berisi `--password <PASSWORD>`. Password salah → exit 3.
- Beberapa path → `data` berisi `files[]` + `total`, `supported`, `failed`; status `partial`
  dan exit 4 bila sebagian gagal. PDF gagal di-parse dicatat di `error` item terkait.
- Ekstensi tidak sesuai format nyata → warning, tetap diproses.
- DOCX baru sebatas deteksi format (struktur DOCX di E5).

## `doreader read <file>`

**Belum diimplementasikan (exit 5)** — target E3–E7. Pipeline satu perintah: inspect →
teks/OCR otomatis → metadata → tabel → bundle.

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

**Aktif di E2 untuk PDF** (DOCX → exit 5 sampai E5). Teks berurutan dengan penanda
`<!-- page: N -->` … `<!-- /page -->`. Urutan baca memakai XY-cut rekursif (kolom dibaca
kolom-per-kolom; header/footer lebar tetap di luar kolom). Normalisasi Unicode: ligatur
(`ﬁ`→`fi`, `ﬂ`→`fl`, `ﬃ`→`ffi`, …), spasi tak biasa (NBSP/en/em space/ideographic) → spasi
biasa, zero-width/soft hyphen dibuang, NFC.

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman (mis. `2,5-6`); urutan dipertahankan |
| `--mode MODE` | `layout` | `plain` (paragraf satu baris) \| `blocks` (baris per blok) \| `layout` (celah antar-span dipertahankan) |
| `--max-chars N` | 40000 | Batas keluaran; bila terpotong ada penanda + saran `--pages` |
| `--password PW` | — | Password PDF terenkripsi |

- Warning yang mungkin muncul: halaman tanpa lapisan teks (saran `--ocr auto`), teks
  garbled/rusak (rasio karakter valid & panjang token; saran OCR), PDF rusak ringan yang
  dipulihkan otomatis, ekstensi tidak sesuai.
- PDF rusak total, password salah/tidak ada → error terstruktur exit code 3.
- Bila `--max-chars` memotong: `data.truncated: true`, `data.text` memuat penanda
  `[... terpotong: menampilkan K dari T karakter. …]`, `warnings` dan `next` memuat perintah
  `doreader text "…" --pages … --max-chars N` untuk melanjutkan.

## `doreader tables <file>`

Ekstrak tabel ke Markdown/JSON/CSV (`--format csv` menghasilkan CSV, atau file di `--out`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman |
| `--out DIR` | temp | Folder output CSV/JSON |
| `--format` | `md` | `md` \| `json` \| `csv` |

## `doreader metadata <file>`

**Aktif di E2 untuk PDF** (DOCX → exit 5 sampai E5). Metadata PDF core (Info dict) + XMP.

| Opsi | Default | Keterangan |
|---|---|---|
| `--password PW` | — | Password PDF terenkripsi |
| `--format` | `md` | `md` \| `json` |

Field JSON: `format`, `pdf_version`, `pages`, `encrypted`, `title`, `author`, `subject`,
`keywords`, `creator`, `producer`, `creation_date`/`mod_date` (tanggal mentah PDF),
`created`/`modified` (ISO 8601), `trapped`, `page_size` (halaman pertama), `page_sizes`
(agregat per ukuran + `count`, label A3/A4/A5/Letter/Legal, orientasi, mm), `xmp` (string
mentah atau `null`), `xmp_fields` (field umum hasil parsing best-effort). Title/author/
subject/keywords jatuh ke nilai XMP bila Info dict kosong.

## `doreader outline <file>`

**Aktif di E2 untuk PDF** (DOCX → exit 5 sampai E5). Daftar bookmark PDF.

| Opsi | Default | Keterangan |
|---|---|---|
| `--password PW` | — | Password PDF terenkripsi |
| `--format` | `md` | `md` \| `json` |

Field JSON: `format`, `pages`, `has_outline`, `count`, `outline: [{level, title, page}]`
(page `null` bila target di luar jangkauan). PDF tanpa bookmark → status `ok`, daftar kosong,
`next` berisi saran `doreader text`.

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
