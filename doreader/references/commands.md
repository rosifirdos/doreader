# Referensi perintah `doreader`

> Status: **E4 (PDF scan & OCR)**. Semua perintah PDF sudah aktif: `doctor`, `inspect`, `read`,
> `text`, `tables`, `metadata`, `outline`, `images`, `pages`, dan `ocr`. `batch` (E7) serta
> perintah DOCX masih mengembalikan error terstruktur exit code 5.
> Semua perintah mendukung `--format md|json` (default `md`); `tables` juga `csv`.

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
- `ocr.backends[]` berisi `name`, `dist`, `installed`, `usable`, `is_default`, `languages`
  (RapidOCR: `["id","en"]` bila usable; Tesseract: kode tessdata yang terpasang + `binary`).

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

**Aktif di E4 untuk PDF** (DOCX → exit 5 sampai E5). Pipeline satu perintah: teks →
OCR (bila perlu) → metadata → tabel → (opsional) gambar → bundle di `--out DIR` (default
`<temp>/doreader/<slug>`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--out DIR` | temp | Folder output bundle (langsung di `DIR`) |
| `--pages RANGE` | semua | Rentang halaman |
| `--ocr MODE` | `auto` | `auto` (halaman `none`/`partial` saja) \| `force` (semua halaman, abaikan cache) \| `never` (tanpa backend) |
| `--lang LANGS` | `id+en` | Bahasa OCR (`id`, `en`, `id+en`, alias `ind`/`eng`) |
| `--tables / --no-tables` | aktif | Ekstraksi tabel ke `tables/` |
| `--images` | nonaktif | Ekstrak gambar ke `images/` + `images.json` |
| `--max-chars N` | 40000 | Batas isi yang dicetak ke stdout |
| `--password PW` | — | Password dokumen terenkripsi |

Artefak yang ditulis: `content.md` (teks berurutan dengan penanda `<!-- page: N -->` …
`<!-- /page -->`, penanda sumber `<!-- source: … -->` bila OCR dipakai, rujukan
`[Tabel N → tables/table-NNN.csv]`, dan gambar `![Gambar N: hal. P](images/image-NNN.ext)`
bila `--images`), `meta.json`, `manifest.json`, `tables/tables.json` +
`tables/table-NNN.csv` (bila `--tables`), `images/images.json` + gambar (bila `--images`),
serta `ocr.json` + `.ocr-cache.json` (hanya bila pipeline OCR dijalankan).

- Data JSON: `format`, `bundle_dir`, `out_dir`, `pages_total`, `pages`, `ocr_mode`,
  `ocr_lang`, `ocr_backend` (null bila OCR tidak berjalan), `ocr_pages` (nomor halaman hasil
  OCR), `ocr_json` (path absolut atau null), `tables_requested`, `images_requested`,
  `truncated`, `chars_total`, `chars_returned`, `text`, `outputs` (`bundle`, `content`,
  `meta`, `manifest`, `tables_json`, `tables[]` path absolut CSV, `images_json`, `images[]`,
  `ocr`), `counts` (`pages`, `tables`, `images`), `tables` (metadata tabel), `images`
  (metadata gambar).
- `manifest.json`: `schema_version`, `command: "read"`, `status`, `source`, `output_dir`,
  `outputs` (sama dengan `data.outputs`), `counts`, `warnings`, `next`.
- Bila `--tables` aktif dan tidak ada tabel: status `ok`, `counts.tables: 0`,
  `outputs.tables: []`, warning berisi saran `doreader pages …` + `next`.
- Bila `--max-chars` memotong: `data.truncated: true`, `data.text` berisi penanda
  `[... terpotong: …]` + saran `doreader text … --pages …`; `content.md` di disk selalu
  lengkap (tidak terpotong).
- **OCR (E4):** `--ocr auto` hanya memproses halaman `text_layer` `none`/`partial`; bila
  semua halaman bertext-layer penuh, backend tidak diprobe dan tidak ada `ocr.json`/penanda
  sumber. `--ocr force` meng-OCR semua halaman terpilih dan mengabaikan cache. `--ocr never`
  tidak pernah memilih/mengimpor/memanggil backend dan tidak membuat `ocr.json`/cache; halaman
  tanpa teks diberi warning.
- Saat OCR berjalan, `ocr.json` mencatat setiap halaman terpilih (`source: "text-layer"` atau
  `"ocr"` + confidence/backend/lang) dan `content.md` memuat `<!-- source: text-layer -->`
  atau `<!-- source: ocr (<backend>, confidence: 0.99) -->`. Halaman `partial`/`none` yang
  tetap gagal/kosong, confidence rendah (< 0.6), atau `--ocr never` pada halaman scan memunculkan
  warning + saran `doreader pages`. Tanpa backend OCR: `read` tetap exit 0 dengan teks
  text-layer + warning berisi `pip install -r requirements-ocr.txt` (bukan exit 5).
- PDF terenkripsi, rusak total → exit 3; halaman di luar jangkauan/argumen salah → exit 2;
  DOCX → exit 5 (E5). `--password` tidak pernah ditulis ke manifest/log.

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

**Aktif di E3 untuk PDF** (pdfplumber; DOCX → exit 5 sampai E5). Mengekstrak tabel per
halaman ke CSV + `tables.json` + Markdown inline. `--out DIR` menulis artefak ke
`DIR/tables/` (`tables.json` + `table-001.csv`, `table-002.csv`, …; default
`<temp>/doreader/<slug>/tables/`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman (urutan dipertahankan) |
| `--out DIR` | temp | Folder output; artefak di `DIR/tables/` |
| `--format` | `md` | `md` (ringkasan + tabel Markdown + path CSV) \| `json` (envelope berisi metadata + sel) \| `csv` (baris CSV; multi-tabel dipisah baris kosong) |
| `--password PW` | — | Password PDF terenkripsi |

- `tables.json`: `schema_version`, `format: "pdf"`, `pages_total`, `pages`, `count`,
  `tables[]` dengan `{index (1-based), page, rows, cols, bbox: [x0,y0,x1,y1] (pt, dibulatkan
  2 desimal), file, merged, merged_cells, path}`. `data.tables[]` di JSON menambahkan
  `path` absolut CSV; `data.out_dir`, `data.tables_json` juga absolut.
- **Sel gabungan/kompleks** (FR-21): pdfplumber mendeteksi rentang sel dari geometri garis.
  Representasi konsisten di CSV, JSON, dan Markdown: teks berada di sel kiri-atas, sel yang
  tercakup diisi string kosong sehingga jumlah kolom tidak bergeser. `merged_cells[]`
  berisi `{row, col, rowspan, colspan, value}` dengan `row`/`col` 0-based. Bila ada sel
  gabungan, muncul warning. Bila geometri tidak yakin (batas sel tidak sejajar grid / sel
  kosong tak terduga), warning "struktur ditandai tidak pasti" ditambahkan; tabel tetap
  dikeluarkan dengan grid terbaik.
- **Tidak ada tabel** (FR-22): exit 0, status `ok`, `count: 0`, `tables: []`,
  `tables.json` tetap ditulis, warning menyebut "tidak ada tabel" + saran perintah
  `doreader pages "<file>" --pages … --dpi 150 --out …`; `next` berisi saran itu.
- PDF terenkripsi (tanpa/salah password), PDF rusak total, format tak didukung → exit 3;
  `--pages` salah/di luar jangkauan → exit 2; DOCX → exit 5 (E5). PDF rusak ringan
  dipulihkan otomatis + warning. Artefak `table-*.csv`/`tables.json` lama di folder output
  yang sama dihapus agar hasil deterministik.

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

**Aktif di E3 untuk PDF** (P2; DOCX → exit 5 sampai E6). Mengekstrak gambar tertanam ke
`DIR/images/` (`image-001.<ext>`, `image-002.<ext>`, …) + `DIR/images/images.json`
(default `<temp>/doreader/<slug>/images/`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman |
| `--out DIR` | temp | Folder output; artefak di `DIR/images/` |
| `--password PW` | — | Password PDF terenkripsi |
| `--ocr-images` | nonaktif | OCR teks pada gambar (belum aktif; warning + gambar tetap diekstrak) |
| `--lang LANGS` | `id+en` | Bahasa OCR |

- Format asli dipertahankan bila memungkinkan (`ext` dari PyMuPDF, fallback Pillow, terakhir
  `bin`); file diberi nama deterministik dan **dedupe berdasarkan SHA-256** — gambar identik
  hanya ditulis sekali, semua halaman asal dicatat di `pages[]`.
- `images.json`: `schema_version`, `format: "pdf"`, `pages_total`, `pages`, `count`,
  `images[]` dengan `{index, file, format, width, height, size_bytes, sha256, page, pages,
  xrefs, path (absolut)}`. Data JSON memuat daftar yang sama di `data.images[]`, plus
  `data.out_dir`, `data.images_json`, `data.count`.
- Batas keamanan: maksimal 50 MiB per gambar dan 500 gambar unik; yang melebihi dilewati
  dengan warning. PDF tanpa gambar → status `ok`, daftar kosong, `images.json` tetap ditulis.
- PDF terenkripsi/rusak total/format tak didukung → exit 3; `--pages` salah → exit 2;
  DOCX → exit 5 (E6).

## `doreader pages <file>`

**Aktif di E3 untuk PDF** (DOCX → exit 5 sampai E6). Merender halaman PDF terpilih ke PNG
agar bisa dibaca visual oleh agent. File `page-NNN.png` ditulis langsung ke `--out DIR`
(default `<temp>/doreader/<slug>/pages/`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Halaman yang dirender (urutan dipertahankan) |
| `--dpi N` | 150 | Resolusi render (bilangan bulat 36–600) |
| `--out DIR` | temp | Folder output PNG |
| `--password PW` | — | Password PDF terenkripsi |

- Data JSON: `format`, `pages_total`, `pages`, `dpi`, `out_dir`, `count`, `files[]`
  dengan `{page, path (absolut), width_px, height_px, size_bytes}`. Markdown mencetak daftar
  path + ukuran piksel.
- PNG valid (bisa dibuka Pillow); halaman A4 595×842 pt pada 150 DPI ≈ 1240×1754 px.
- `--dpi` di luar 36–600 / bukan angka, atau `--pages` salah → exit 2; PDF
  terenkripsi/rusak total/format tak didukung → exit 3; DOCX → exit 5 (E6).

## `doreader ocr <file>`

**Aktif di E4 untuk PDF** (DOCX → exit 5 sampai E5). OCR lokal halaman scan/hybrid dengan
backend RapidOCR (default) atau Tesseract (opsional); hasil di `ocr.json` (teks, confidence,
sumber, backend, bahasa per halaman) + Markdown berpenanda halaman/sumber di stdout.

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman |
| `--lang LANGS` | `id+en` | Bahasa OCR (`id`, `en`, `id+en`, alias `ind`/`eng`) |
| `--out DIR` | temp | Folder output untuk `ocr.json` + `.ocr-cache.json` |
| `--force` | nonaktif | Abaikan cache OCR, OCR ulang halaman terpilih |
| `--dpi N` | 300 | Resolusi render halaman sebelum OCR (bilangan bulat 72–600) |
| `--password PW` | — | Password PDF terenkripsi |

- `ocr.json`: `schema_version`, `command: "ocr"`, `status`, `format: "pdf"`, `source`,
  `backend`, `languages`, `lang`, `dpi`, `pages_total`, `pages_selected`, `count`,
  `confidence_avg`, `pages[]` dengan `{page, source: "ocr", text, confidence, backend, lang,
  cached, duration_ms}`, `warnings`.
- Data JSON: `format`, `backend`, `languages`, `lang`, `dpi`, `pages_total`, `pages`,
  `count`, `confidence_avg`, `out_dir`, `ocr_json`, `cached_pages`, `computed_pages`,
  `pages_detail`, `text`.
- Cache `.ocr-cache.json` disimpan di folder `--out`, kunci berbasis SHA-256 file + halaman +
  DPI + bahasa + backend. Run kedua dengan parameter sama memakai cache (`cached_pages`
  bertambah); `--force` menghitung ulang.
- Tanpa backend OCR → exit 5 dengan `hint` berisi `pip install -r requirements-ocr.txt` dan
  `error.details` berisi laporan backend; bahasa tidak didukung/`--dpi`/`--pages` salah → exit 2;
  PDF rusak/terenkripsi tanpa/salah password → exit 3. Password tidak pernah dicatat.
- Confidence rendah (< 0.6) atau halaman kosong → warning + `next` saran `doreader pages`.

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
