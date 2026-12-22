# Referensi perintah `doreader`

> Status: **E8 (integrasi agent: aktivasi otomatis, SKILL.md & references)**. Semua perintah
> aktif: `doctor`, `inspect`, `read`, `text`, `tables`, `metadata`, `outline`, `images`,
> `pages`, `ocr`, dan `batch`. Untuk DOCX, `pages`/`ocr` khusus PDF; `read --images` dan
> `--ocr-images` aktif. Semua perintah mendukung `--format md|json` (default `md`); `tables`
> juga `csv`. Panduan instalasi skill: lihat bagian "Skrip instalasi" di akhir dokumen ini.

## Konvensi umum

- `FILE`, `PATH`, `INPUT` ditampilkan sebagai path absolut di output JSON.
- `--out DIR`: folder artefak. Default: `<folder temp sistem>/doreader/<slug>`.
- `--pages RANGE`: sintaks `1,3-5,9` (1-based, inklusif, urutan dipertahankan; duplikat
  dihapus, kemunculan pertama dipertahankan). Di luar jangkauan/sintaks salah → exit 2.
  Khusus PDF; pada DOCX (`text`/`tables`/`read`/`images`) → exit 2 dengan saran memakai penanda section.
- `--max-chars N`: default `40000` (minimal 1). Bila terpotong muncul penanda
  `[... terpotong: ...]` beserta perintah lanjutan.
- `--tracked-changes final|all`: default `final`. Pada DOCX, `final` menerima sisipan dan
  mengabaikan hapusan; `all` menampilkan keduanya sebagai `{+sisipan+}` / `{-hapusan-}`.
- `--password`: password PDF terenkripsi; tidak pernah ditulis ke manifest/log. DOCX
  terenkripsi selalu ditolak dengan exit 3 (simpan ulang tanpa enkripsi).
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

**Aktif di E1/E2/E5.** Mendeteksi format nyata dari magic bytes (`%PDF`, ZIP/OOXML, OLE) — bukan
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

Untuk DOCX (E5), `inspect` memvalidasi paket OOXML dan menambah struktur berikut (tanpa field
PDF seperti `text_layer`/`pages_without_text`):

| Field DOCX | Keterangan |
|---|---|
| `sections` | Jumlah section |
| `paragraphs` | Jumlah paragraf body (termasuk di dalam tabel) |
| `tables` | Jumlah tabel (termasuk tabel bersarang) |
| `images` | Jumlah gambar pada body + header/footer |
| `headers`, `footers` | Jumlah part header/footer unik |
| `headers_footers` | `{headers, footers}` |
| `has_headers`, `has_footers` | Ada/tidak header/footer |
| `footnotes`, `endnotes` | Jumlah catatan (tanpa separator) |
| `comments`, `has_comments` | Jumlah komentar |
| `metadata` | Ringkasan: `title`, `subject`, `creator`, `keywords`, `created`, `modified`, `last_modified_by`, `revision`, `company`, `application` |
| `recommended` | Selalu `"read"` untuk DOCX yang didukung |

- Opsi: `--password PW` (PDF terenkripsi), `--format md|json`.
- PDF terenkripsi tanpa password → status `ok`, exit 0, `locked: true`, `recommended: "password"`,
  warning + `next` berisi `--password <PASSWORD>`. Password salah → exit 3.
- Beberapa path → `data` berisi `files[]` + `total`, `supported`, `failed`; status `partial`
  dan exit 4 bila sebagian gagal. PDF/DOCX gagal di-parse dicatat di `error` item terkait.
- Ekstensi tidak sesuai format nyata → warning, tetap diproses.
- `.doc` legacy, DOCX terenkripsi, ZIP rusak, atau OOXML bukan DOCX → error terstruktur exit 3
  dengan `hint`/`next` (konversi ke `.docx`, salinan utuh, atau `doreader doctor`).

## `doreader read <file>`

**Aktif di E4 untuk PDF dan E5 untuk DOCX.** Pipeline satu perintah: teks → OCR (bila perlu,
PDF) → metadata → tabel → (opsional) gambar → bundle di `--out DIR` (default
`<temp>/doreader/<slug>`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--out DIR` | temp | Folder output bundle (langsung di `DIR`) |
| `--pages RANGE` | semua | Rentang halaman |
| `--ocr MODE` | `auto` | `auto` (halaman `none`/`partial` saja) \| `force` (semua halaman, abaikan cache) \| `never` (tanpa backend) |
| `--lang LANGS` | `id+en` | Bahasa OCR (`id`, `en`, `id+en`, alias `ind`/`eng`) |
| `--tables / --no-tables` | aktif | Ekstraksi tabel ke `tables/` |
| `--images` | nonaktif | Ekstrak gambar ke `images/` + `images.json` (PDF & DOCX; rujukan inline di `content.md`) |
| `--max-chars N` | 40000 | Batas isi yang dicetak ke stdout |
| `--tracked-changes final\|all` | `final` | Tampilan tracked changes DOCX |
| `--password PW` | — | Password PDF terenkripsi |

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
- PDF terenkripsi, rusak total → exit 3; halaman di luar jangkauan/argumen salah → exit 2.
  `--password` tidak pernah ditulis ke manifest/log.
- **DOCX (E5):** menulis `content.md`, `meta.json`, `manifest.json`, dan (bila `--tables`)
  `tables/tables.json` + `tables/table-NNN.csv`. `content.md` memuat `<!-- section: N -->`,
  `<!-- header: default|first|even -->` … `<!-- /header -->`,
  `<!-- footer: default|first|even -->` … `<!-- /footer -->`, heading Markdown, daftar,
  hyperlink, `<!-- page break -->`, `[Gambar: alt]` (atau rujukan inline `![alt](images/image-NNN.ext)` bila `--images`),
  `[Tabel N → tables/table-NNN.csv]` (atau tabel Markdown inline bila `--no-tables`),
  `Footnote [^1]` / `Footnote [^1]: …`, `Endnote [^endnote-1]: …`, dan
  `Komentar (Nama, YYYY-MM-DD): teks`. Tanpa `--images`, gambar tetap berupa penanda
  `[Gambar: alt]`; objek tertanam ditandai `[Objek tertanam: OLE]`, `[Diagram: alt]`, atau
  `[SmartArt: alt]` tanpa diekstrak. Dengan `--images`, gambar menjadi rujukan inline
  `![alt](images/image-NNN.ext)` di posisi kemunculan dan file + `images/images.json`
  ditulis; DOCX tanpa gambar tidak membuat folder `images/`. `--pages` pada DOCX → exit 2.
- Data JSON DOCX: `format: "docx"`, `bundle_dir`, `out_dir`, `sections`, `tracked_changes`,
  `tables_requested`, `images_requested`, `truncated`, `chars_total`, `chars_returned`, `text`,
  `outputs` (`bundle`, `content`, `meta`, `manifest`, `tables_json`, `tables[]`, `images_json`,
  `images[]`, `ocr`), `counts` (`sections`, `tables`, `images`, `footnotes`, `endnotes`,
  `comments`, `headers`, `footers`), `tables`, `images`, `image_occurrences`,
  `embedded_objects`, `headers_footers`, `comments`, `footnotes`, `endnotes`. Manifest DOCX
  menambahkan field yang sama (`headers_footers`, `comments`, `footnotes`, `endnotes`,
  `tracked_changes`; `images`, `image_occurrences`, `embedded_objects` bila `--images`) agar
  bisa dipakai agent tanpa membuka `content.md`. `meta.json` memakai bentuk payload
  `metadata` DOCX.
- DOCX minimal (tanpa tabel/gambar/header) → status `ok`, `counts` bernilai 0, `tables.json`
  tetap ditulis dengan `tables: []`, tanpa warning.
- `.doc` legacy, DOCX terenkripsi, ZIP rusak → exit 3 terstruktur.

## `doreader text <file>`

**Aktif di E2 untuk PDF dan E5 untuk DOCX.** PDF: teks berurutan dengan penanda
`<!-- page: N -->` … `<!-- /page -->`. Urutan baca memakai XY-cut rekursif (kolom dibaca
kolom-per-kolom; header/footer lebar tetap di luar kolom). Normalisasi Unicode: ligatur
(`ﬁ`→`fi`, `ﬂ`→`fl`, `ﬃ`→`ffi`, …), spasi tak biasa (NBSP/en/em space/ideographic) → spasi
biasa, zero-width/soft hyphen dibuang, NFC.

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman (mis. `2,5-6`); urutan dipertahankan |
| `--mode MODE` | `layout` | `plain` (paragraf satu baris) \| `blocks` (baris per blok) \| `layout` (celah antar-span dipertahankan) |
| `--max-chars N` | 40000 | Batas keluaran; bila terpotong ada penanda + saran lanjutan |
| `--tracked-changes final\|all` | `final` | DOCX: `final` (sisipan diterima, hapusan diabaikan) \| `all` (`{+…+}`/`{-…-}`) |
| `--password PW` | — | Password PDF terenkripsi |

- Warning yang mungkin muncul: halaman tanpa lapisan teks (saran `--ocr auto`), teks
  garbled/rusak (rasio karakter valid & panjang token; saran OCR), PDF rusak ringan yang
  dipulihkan otomatis, ekstensi tidak sesuai.
- PDF rusak total, password salah/tidak ada → error terstruktur exit code 3.
- Bila `--max-chars` memotong: `data.truncated: true`, `data.text` memuat penanda
  `[... terpotong: menampilkan K dari T karakter. …]`, `warnings` dan `next` memuat perintah
  `doreader text "…" --pages … --max-chars N` untuk melanjutkan.
- **DOCX (E5):** body ditelusuri berurutan sehingga paragraf, tabel, gambar, dan text box
  (`w:txbxContent`) muncul di posisi aslinya. Heading dari style/`outlineLvl` menjadi
  `#`…`######`, daftar bullet (`- `) / bernomor (`1. `) dengan indentasi dua spasi per level,
  bold `**…**`, italic `*…*`, keduanya `***…***`, hyperlink `[teks](url)` atau `#anchor`,
  page break `<!-- page break -->`, gambar `[Gambar: alt]` / `[Gambar]`. Header/footer per
  section ditampilkan dengan penanda `<!-- section: N -->`, `<!-- header: … -->`,
  `<!-- footer: … -->`; field dinormalisasi menjadi `{{PAGE}}`, `{{NUMPAGES}}`, dst.
  Text box disisipkan setelah paragraf pemiliknya. Footnote/endnote dirujuk di posisi
  kemunculan (`[^1]`, `[^endnote-1]`) dan definisinya ditambahkan di akhir; komentar muncul
  setelah paragraf jangkar (`Komentar (Penulis, YYYY-MM-DD): teks`).
  Data JSON: `format`, `tracked_changes`, `sections`, `truncated`, `chars_total`,
  `chars_returned`, `text`, `headers_footers` (per section: `index`, `title_page`,
  `headers`/`footers` untuk `default`/`first`/`even` berisi `present`, `linked_to_previous`,
  `part`, `fields`, `text`), `comments` (author, date, date_display, initials, text, anchor),
  `footnotes`/`endnotes` (`number`, `id`, `text`), dan `tables` ringkas.
  `--pages` pada DOCX → exit 2.

## `doreader tables <file>`

**Aktif di E3 untuk PDF (pdfplumber) dan E5 untuk DOCX.** Mengekstrak tabel per
halaman/section ke CSV + `tables.json` + Markdown inline. `--out DIR` menulis artefak ke
`DIR/tables/` (`tables.json` + `table-001.csv`, `table-002.csv`, …; default
`<temp>/doreader/<slug>/tables/`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman (urutan dipertahankan) |
| `--out DIR` | temp | Folder output; artefak di `DIR/tables/` |
| `--format` | `md` | `md` (ringkasan + tabel Markdown + path CSV) \| `json` (envelope berisi metadata + sel) \| `csv` (baris CSV; multi-tabel dipisah baris kosong) |
| `--tracked-changes final\|all` | `final` | DOCX: tampilan teks sel untuk tracked changes |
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
- **DOCX (E5):** setiap tabel menjadi `table-NNN.csv` (CSV `\n`, UTF-8) + entri di
  `tables.json`. `data.tables[]`/`tables.json.tables[]` berisi `{index, section, paragraph,
  anchor: {section, paragraph, cell_path}, rows, cols, file, header_row, header_rows,
  merged, merged_cells, nested, parent, cell, path}`. `paragraph` adalah indeks paragraf body
  global 1-based; `anchor.cell_path` kosong untuk tabel body dan berisi
  `{table, row, col}` untuk tabel bersarang. Baris header dideteksi dari `w:tblHeader`
  (`header_row`, `header_rows`). Sel gabungan `gridSpan`/`vMerge` disimpan sebagai teks di
  sel kiri-atas, sel tercakup dikosongkan sehingga jumlah kolom logis tetap;
  `merged_cells[]` berisi `{row, col, rowspan, colspan, value}` 0-based + warning. Tabel
  bersarang diekstrak sebagai entri terpisah (`nested: true`, `parent`, `cell: [row, col]`)
  dan sel induk merujuk `[Tabel N]`; `tables.json` memuat field `notes` yang menjelaskan
  representasi ini. `--pages` pada DOCX → exit 2. DOCX tanpa tabel → `count: 0`,
  `tables: []`, `tables.json` tetap ditulis, tanpa warning; format `md` mencetak
  "Tidak ada tabel pada dokumen DOCX ini."
- PDF terenkripsi (tanpa/salah password), PDF rusak total, format tak didukung → exit 3;
  `--pages` salah/di luar jangkauan → exit 2. PDF rusak ringan dipulihkan otomatis + warning.
  Artefak `table-*.csv`/`tables.json` lama di folder output yang sama dihapus agar hasil
  deterministik.

## `doreader metadata <file>`

**Aktif di E2 untuk PDF dan E5 untuk DOCX.** Metadata PDF core (Info dict) + XMP.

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

**DOCX (E5):** field JSON: `format: "docx"`, `title`, `subject`, `creator`, `keywords`,
`created`, `modified`, `last_modified_by`, `revision`, `company`, `application`,
`app_version`, `category`, `description`, `content_status`, `last_printed`, `core`
(seluruh core props), `app` (extended/app props: company, application, app_version, pages,
words, characters, paragraphs, lines, manager, template, total_time, doc_security), dan
`custom` (properti kustom dengan tipe dipertahankan: string, integer, float, boolean, null
atau string tanggal). Field yang tidak ada bernilai `null`; `custom` kosong `{}`.

## `doreader outline <file>`

**Aktif di E2 untuk PDF dan E5 untuk DOCX.** PDF: daftar bookmark.

| Opsi | Default | Keterangan |
|---|---|---|
| `--password PW` | — | Password PDF terenkripsi |
| `--format` | `md` | `md` \| `json` |

Field JSON: `format`, `pages`, `has_outline`, `count`, `outline: [{level, title, page}]`
(page `null` bila target di luar jangkauan). PDF tanpa bookmark → status `ok`, daftar kosong,
`next` berisi saran `doreader text`.

**DOCX (E5):** heading dideteksi dari style heading (termasuk pewarisan `basedOn`) atau
`w:outlineLvl`; field JSON: `format: "docx"`, `sections`, `has_outline`, `count`,
`outline: [{level, title}]` (level 1–6). DOCX tanpa heading → status `ok`, daftar kosong,
`next` berisi saran `doreader text`.

## `doreader images <file>`

**Aktif di E3 untuk PDF dan E6 untuk DOCX.** Mengekstrak gambar tertanam ke `DIR/images/`
(`image-001.<ext>`, `image-002.<ext>`, …) + `DIR/images/images.json`
(default `<temp>/doreader/<slug>/images/`).

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Rentang halaman (khusus PDF; DOCX → exit 2) |
| `--out DIR` | temp | Folder output; artefak di `DIR/images/` |
| `--password PW` | – | Password PDF terenkripsi |
| `--ocr-images` | nonaktif | OCR teks pada gambar via backend E4 (DOCX; PDF belum aktif → warning) |
| `--lang LANGS` | `id+en` | Bahasa OCR (`id`, `en`, `id+en`, alias `ind`/`eng`) |

- **PDF:** format asli dipertahankan bila memungkinkan (`ext` dari PyMuPDF, fallback Pillow,
  terakhir `bin`); file diberi nama deterministik dan **dedupe berdasarkan SHA-256** – gambar
  identik hanya ditulis sekali, semua halaman asal dicatat di `pages[]`. `images.json`:
  `schema_version`, `format: "pdf"`, `pages_total`, `pages`, `count`, `images[]` dengan
  `{index, file, format, width, height, size_bytes, sha256, page, pages, xrefs, path}`.
- **DOCX (E6):** menelusuri body, tabel (termasuk sel bersarang), header/footer, dan text box
  berurutan. Nama file selalu deterministik `image-NNN.<ext>` (tidak memakai nama internal
  paket); format asli dipertahankan, dedupe SHA-256 – duplikat menunjuk `file`/`path` yang
  sama dan mencatat anchor + alt masing-masing di `occurrences[]`. `images.json`:
  `schema_version`, `format: "docx"`, `sections`, `count` (gambar unik),
  `occurrence_count`, `images[]` (`{index, file, format, width, height, size_bytes, sha256,
  anchor: {section, paragraph, cell_path}, alt, path, occurrences[], text, ocr}`),
  `occurrences[]`, `embedded_objects[]`, dan `ocr` bila `--ocr-images`.
- **Objek tertanam (FR-54):** OLE/chart/SmartArt hanya dicatat di `embedded_objects[]`
  (`{type, anchor, name, alt, prog_id?, part?}`) dan ditandai di teks; tidak diekstrak atau
  dieksekusi. Gambar EMF/WMF tetap diekstrak dengan format asli + warning bahwa format tidak
  didukung untuk pratinjau/OCR.
- **`--ocr-images` (FR-53):** menjalankan backend OCR E4 pada gambar DOCX (EMF/WMF dilewati)
  dan mengisi `images[].text`, `images[].ocr` (`{text, confidence, backend, lang}`),
  `occurrences[].text`, serta `data.ocr` (`{enabled, available, backend, lang, languages}`).
  Tanpa backend: exit 0 + warning + `next: ["pip install -r requirements-ocr.txt"]`; kegagalan
  OCR per gambar dicatat sebagai warning dan tidak menggagalkan ekstraksi.
- **DOCX tanpa gambar:** sukses, `count: 0`, `occurrences: []`, `images_json: null`, folder
  `images/` tidak dibuat. `--pages` pada DOCX → exit 2; DOCX rusak/`.doc` → exit 3.
- Batas keamanan: maksimal 50 MiB per gambar dan 500 gambar unik; yang melebihi dilewati
  dengan warning. Semua file ditulis di dalam `--out` (path internal paket tidak pernah dipakai
  sebagai nama/lokasi output).
- PDF terenkripsi/rusak total/format tak didukung → exit 3; `--pages` salah → exit 2.

## `doreader pages <file>`

**Aktif di E3 untuk PDF** (DOCX → exit 5; khusus PDF). Merender halaman PDF terpilih ke PNG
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
  terenkripsi/rusak total/format tak didukung → exit 3; DOCX → exit 5.

## `doreader ocr <file>`

**Aktif di E4 untuk PDF** (khusus PDF; DOCX → exit 5). OCR lokal halaman scan/hybrid dengan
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

Proses banyak file/folder/glob → bundle per file (`<out>/<slug>/`) + `<out>/manifest.json` +
ringkasan stdout. Format dideteksi dari isi (magic bytes), bukan ekstensi; file tak didukung
dicatat `skipped` (bukan crash).

| Opsi | Default | Keterangan |
|---|---|---|
| `--out DIR` | temp | Folder output semua bundle (default `<temp>/doreader/batch`) |
| `--tasks LIST` | `text,tables,metadata` | Subset `text,tables,metadata,images,ocr`, dipisah koma (duplikat diabaikan) |
| `--jobs N` | 1 | Pekerja paralel (bilangan bulat ≥ 1) |
| `--resume` | nonaktif | Lewati file yang sudah selesai (`status: "ok"`) menurut manifest lama |
| `--recursive` | nonaktif | Telusuri folder & glob secara rekursif |
| `--continue-on-error / --no-continue-on-error` | aktif | Lanjutkan meski ada file gagal |
| `--fail-fast` | nonaktif | Hentikan pada kegagalan pertama (berurutan, sisa file `skipped`) |

- **Input:** banyak path file, folder (top-level; `--recursive` menelusuri subfolder), dan pola
  glob (`*`, `?`, `[...]`); duplikat digabung. Urutan `files[]` di manifest selalu terurut
  deterministik berdasarkan path absolut (input). Folder output lama (`<out>/manifest.json` dan
  bundle ber-`manifest.json`) diabaikan saat discovery.
- **Slug:** `slugify(stem)`; nama bentrok mendapat sufiks deterministik `-2`, `-3`, … sesuai
  urutan path. Saat `--resume`, slug lama dipertahankan. Bundle selalu berada di `<out>/<slug>/`
  (slug disanitasi; tidak ada penulisan di luar `--out`).
- **Tugas (`--tasks`):** `text` → `content.md`; `tables` → `tables/`; `metadata` → `meta.json`;
  `images` → `images/`; `ocr` → OCR halaman scan (otomatis bila backend tersedia) dan, bila
  digabung dengan `images`, OCR gambar DOCX (`ocr_images`). Tanpa `text`/`ocr`, OCR dimatikan.
  Tiap bundle diproses lewat fungsi pipeline `read` yang sama dengan perintah `read`
  (single source of truth), jadi artefaknya identik dengan `read` untuk opsi yang setara.
- **Paralel (`--jobs N`):** memproses file secara paralel; manifest tetap terurut dan artefak
  sama dengan `--jobs 1` (field `duration_ms` dikecualikan).
- **Galat:** `--continue-on-error` (default) mencatat file gagal lalu lanjut ke file berikutnya;
  `--fail-fast`/`--no-continue-on-error` berhenti di kegagalan pertama secara berurutan dan
  menandai sisa file `skipped` dengan warning. Error per file tersimpan di `files[].error` dan
  `errors[]` (code, message, hint, next, details).
- **`--resume`:** membaca `<out>/manifest.json`; entri `status: "ok"` dipakai ulang (slug,
  output, dan `duration_ms` dipertahankan; bundle tidak diproses ulang), sedangkan file `failed`,
  `skipped`, dan input baru diproses ulang. Bila daftar `--tasks` berbeda dari manifest lama
  atau manifest lama rusak/tidak valid, semua file diproses ulang + warning. Manifest akhir
  selalu lengkap dan konsisten.
- **`manifest.json` batch:** `schema_version`, `command: "batch"`, `status` (`ok`|`partial`),
  `out_dir`, `manifest`, `tasks[]`, `totals {total, ok, failed, skipped, duration_ms}`,
  `summary {total, ok, failed, skipped, tasks, status, duration_ms}`, `files[]` (`input`,
  `slug`, `format`, `status: ok|failed|skipped`, `outputs`, `warnings`, `error`, `duration_ms`),
  `errors[]` (`input`, `slug`, `code`, `message`, `hint`, `next`, `details`), `warnings[]`,
  `next[]`. `outputs` berbentuk sama dengan `read` (`bundle`, `content`, `meta`, `manifest`,
  `tables_json`, `tables`, `images_json`, `images`, `ocr`); untuk `failed`/`skipped` bernilai `{}`.
- **Output stdout:** `--format json` mengembalikan envelope dengan `data` = manifest yang sama
  dengan file; `--format md` mencetak ringkasan (`doreader batch - N file: ...`) + baris
  `[ok]`/`[failed]`/`[skipped]` per file + `warnings`/`next`. Log hanya ke stderr.
- **Exit code:** `0` bila semua file `ok`/`skipped`; `4` bila ada file `failed` (sebagian atau
  semua gagal; file lain tetap selesai) dengan manifest tetap ditulis; `2` untuk argumen/input/
  tasks/jobs/out tidak valid; error terstruktur lain mengikuti kontrak envelope.

## Skrip instalasi (`scripts/install.py`)

Bukan subcommand CLI `doreader`, melainkan skrip mandiri tanpa dependensi untuk memasang folder
skill ke direktori yang dipindai agent dan memvalidasi frontmatter `SKILL.md` sesuai spesifikasi
Agent Skills.

```bash
python doreader/scripts/install.py --agent opencode                 # global (~/.config/opencode/skills/doreader)
python doreader/scripts/install.py --agent claude --scope project   # .claude/skills/doreader
python doreader/scripts/install.py --agent all --scope project      # semua agent di level proyek
python doreader/scripts/install.py --target /path/to/skills         # custom -> /path/to/skills/doreader
python doreader/scripts/install.py --agent opencode --check         # cek instalasi + validitas
python doreader/scripts/install.py --agent opencode --mode link     # symlink (butuh izin OS)
```

| Opsi | Default | Keterangan |
|---|---|---|
| `--agent LIST` | `opencode` (`--check`: `all`) | `opencode`, `claude`, `agents`, `all`, atau dipisah koma |
| `--scope {global,project}` | `global` | `global` = direktori home; `project` = direktori kerja saat ini |
| `--target DIR` | — | Direktori skills kustom (skill di `DIR/doreader`; boleh berulang) |
| `--mode {copy,link}` | `copy` | Salin folder atau buat symlink |
| `--force` | nonaktif | Timpa instalasi yang sudah ada |
| `--dry-run` | nonaktif | Tampilkan rencana tanpa menulis |
| `--check` | nonaktif | Periksa semua lokasi agent (global + proyek) + `--target` |
| `--json` | nonaktif | Keluaran JSON |

Direktori agent yang dipindai: `opencode` → `~/.config/opencode/skills/` (global) atau
`.opencode/skills/` (proyek); `claude` → `~/.claude/skills/` atau `.claude/skills/`;
`agents` → `~/.agents/skills/` atau `.agents/skills/`. Setelah instalasi sukses, skrip mencetak
langkah verifikasi (jalankan `doctor`, muat ulang sesi, uji permintaan dokumen tanpa menyebut
nama skill). Bila skill tidak terpicu, tambahkan `assets/agents-snippet.md` ke `AGENTS.md` /
`CLAUDE.md` proyek (penguatan opsional L3). Folder skill disalin tanpa cache/`__pycache__`/
`*.egg-info`, dan tidak ada file yang ditulis di luar direktori skills tujuan.
Exit code: `0` sukses, `1` gagal (validasi/IO/agent tidak ditemukan), `2` argumen salah.
