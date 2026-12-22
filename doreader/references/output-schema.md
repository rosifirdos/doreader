# Skema output `doreader`

Dokumen ini menjelaskan kontrak output. Skema JSON mesin untuk envelope ada di
`tests/schema/envelope.schema.json` pada repo pengembangan.

## Envelope JSON (semua perintah `--format json`)

CLI mencetak envelope sebagai JSON satu baris yang padat (tanpa indentasi) untuk
menghemat token agen (NFR-07); contoh di bawah diformat agar mudah dibaca. Berkas
artefak di folder output (`manifest.json`, `meta.json`, `tables.json`, dll.) tetap
ditulis rapi dengan indentasi 2 spasi.

```json
{
  "schema_version": "1.0",
  "command": "inspect",
  "status": "ok",
  "source": {
    "path": "D:\\docs\\laporan.pdf",
    "format": "pdf",
    "size_bytes": 482113,
    "sha256": "64 karakter hex"
  },
  "data": { "...": "payload spesifik perintah" },
  "warnings": [],
  "next": ["doreader read \"D:\\docs\\laporan.pdf\" --out ... --tables"],
  "error": null
}
```

| Field | Tipe | Keterangan |
|---|---|---|
| `schema_version` | string | Selalu `"1.0"` |
| `command` | string | Salah satu: `doctor`, `inspect`, `read`, `text`, `tables`, `metadata`, `outline`, `images`, `pages`, `ocr`, `batch`; `cli` untuk error tingkat root sebelum subcommand diketahui |
| `status` | string | `ok` \| `partial` \| `error` |
| `source` | object \| null | `path`, `format`, `size_bytes`, `sha256` (masing-masing boleh null; `doctor` → null) |
| `data` | any | Payload perintah; `null` saat error |
| `warnings` | string[] | Peringatan non-fatal |
| `next` | string[] | Langkah berikutnya yang bisa dieksekusi |
| `error` | object \| null | `null` saat sukses; saat error: `code`, `message`, `hint`, `next`, `details` |

### Objek error

```json
{
  "code": 3,
  "message": "Format 'text' (teks biasa) tidak didukung: catatan.txt",
  "hint": "doreader v1.0 hanya mendukung PDF dan DOCX. Konversi ke PDF terlebih dahulu.",
  "next": ["doreader doctor"],
  "details": { "format": "text", "path": "D:\\docs\\catatan.txt" }
}
```

`code` sama dengan exit code proses: 0 ok, 1 tak terduga, 2 penggunaan, 3 tidak didukung/rusak/
terenkripsi, 4 batch sebagian, 5 dependensi/kapabilitas tidak tersedia.

## Payload `doctor`

```json
{
  "python": { "version": "3.10.0", "implementation": "CPython", "executable": "…", "platform": "…" },
  "packages": {
    "pymupdf": { "installed": true, "version": "1.28.2", "required": true, "role": "PDF core", "dist": "PyMuPDF" },
    "pdfplumber": { "installed": true, "version": "0.11.10", "required": true, "role": "PDF tables", "dist": "pdfplumber" },
    "python-docx": { "installed": true, "version": "1.2.0", "required": true, "role": "DOCX core", "dist": "python-docx" },
    "pillow": { "installed": true, "version": "12.2.0", "required": true, "role": "Gambar & render", "dist": "Pillow" },
    "rapidocr-onnxruntime": { "installed": false, "version": null, "required": false, "role": "OCR default", "dist": "rapidocr-onnxruntime" },
    "pytesseract": { "installed": false, "version": null, "required": false, "role": "OCR opsional (butuh binary tesseract)", "dist": "pytesseract" }
  },
  "ocr": {
    "available": false,
    "default_backend": "rapidocr",
    "backends": [
      { "name": "rapidocr", "dist": "rapidocr-onnxruntime", "installed": false, "usable": false, "is_default": true, "languages": [] },
      { "name": "tesseract", "dist": "pytesseract", "installed": false, "usable": false, "is_default": false, "binary": null, "languages": [] }
    ]
  },
  "formats_supported": ["pdf", "docx"],
  "core_ready": true,
  "ocr_ready": false
}
```

`doctor` tetap mengembalikan `status: "ok"` dan exit 0 walau ada pustaka/OCR yang belum
terpasang; kekurangan dilaporkan lewat `warnings` dan `next`. Bila backend usable,
`backends[].languages` terisi: RapidOCR `["id", "en"]`, Tesseract kode tessdata yang terpasang
(mis. `["eng", "ind"]`).

## Payload `inspect`

Satu path PDF (field deteksi E1 + struktur PDF E2):

```json
{
  "path": "D:\\docs\\scan.pdf",
  "format": "pdf",
  "format_label": "PDF",
  "supported": true,
  "size_bytes": 2150044,
  "sha256": "9f2c…",
  "extension": ".pdf",
  "extension_ok": true,
  "pages": 12,
  "encrypted": false,
  "locked": false,
  "repaired": false,
  "pdf_version": "1.7",
  "text_layer": "partial",
  "text_layer_pages": [
    { "page": 1, "text_layer": "full", "chars": 1520 },
    { "page": 2, "text_layer": "partial", "chars": 12 },
    { "page": 3, "text_layer": "none", "chars": 0 }
  ],
  "pages_without_text": [3, 4, 7],
  "pages_partial_text": [2],
  "has_outline": false,
  "outline_count": 0,
  "garbled": false,
  "metadata": {
    "title": "Laporan Tahunan",
    "author": "Tim Riset",
    "subject": null,
    "keywords": null,
    "creator": null,
    "producer": null,
    "created": "2026-01-15T10:30:00+07:00",
    "modified": null
  },
  "recommended": "ocr"
}
```

- `recommended`: `read` (teks normal), `ocr` (ada halaman tanpa/sebagian teks atau teks
  garbled), `password` (PDF terkunci; `text_layer` dan `has_outline` bernilai `null`).
- `next` berisi perintah sesuai rekomendasi; untuk `ocr`:
  `doreader read "<path>" --out <default-out> --ocr auto --lang id+en`.
- DOCX (E5): field deteksi E1 digabung dengan struktur DOCX:
  `sections`, `paragraphs`, `tables`, `images`, `headers`, `footers`,
  `headers_footers: {headers, footers}`, `has_headers`, `has_footers`,
  `footnotes`, `endnotes`, `comments`, `has_comments`,
  `metadata: {title, subject, creator, keywords, created, modified, last_modified_by,
  revision, company, application}`, dan `recommended: "read"`. Field PDF (`text_layer`,
  `text_layer_pages`, `pages_without_text`, `pages_partial_text`, dll.) tidak ada.
- Beberapa path: `{ "files": [ ... ], "total": 3, "supported": 2, "failed": 1 }` dengan status
  `partial` dan exit 4 bila ada kegagalan; item PDF/DOCX yang gagal memuat `error`.

## Payload `text` (PDF, E2)

```json
{
  "format": "pdf",
  "mode": "layout",
  "pages_total": 20,
  "pages": [2, 5, 6],
  "truncated": false,
  "chars_total": 12345,
  "chars_returned": 12345,
  "text": "<!-- page: 2 -->\n…\n<!-- /page -->\n\n<!-- page: 5 -->\n…"
}
```

- Mode: `plain` | `blocks` | `layout` (default). `text` selalu memuat penanda
  `<!-- page: N -->` … `<!-- /page -->` untuk setiap halaman terpilih (halaman kosong tetap
  ditandai).
- Bila `truncated: true`, `chars_returned` = `--max-chars` dan `text` diakhiri penanda
  `[... terpotong: menampilkan K dari T karakter. …]` yang memuat perintah lanjutan `--pages`.

## Payload `metadata` (PDF, E2)

```json
{
  "format": "pdf",
  "pdf_version": "1.7",
  "pages": 4,
  "encrypted": false,
  "title": "Laporan Tahunan 2026",
  "author": "Tim Riset",
  "subject": "Ringkasan Keuangan",
  "keywords": "laporan, keuangan, 2026",
  "creator": "doreader-fixture",
  "producer": "PyMuPDF",
  "creation_date": "D:20260115103000+07'00'",
  "mod_date": "D:20260220120000Z",
  "created": "2026-01-15T10:30:00+07:00",
  "modified": "2026-02-20T12:00:00+00:00",
  "trapped": null,
  "page_size": {
    "width_pt": 595.0, "height_pt": 842.0,
    "width_mm": 209.9, "height_mm": 297.0,
    "label": "A4", "orientation": "portrait"
  },
  "page_sizes": [
    {
      "width_pt": 595.0, "height_pt": 842.0,
      "width_mm": 209.9, "height_mm": 297.0,
      "label": "A4", "orientation": "portrait", "count": 4
    }
  ],
  "xmp": "<x:xmpmeta …>",
  "xmp_fields": { "title": "…", "author": "…", "creator_tool": "…" }
}
```

- Field yang tidak ada bernilai `null`; `xmp` `null` bila dokumen tidak punya XMP.
- `title`/`author`/`subject`/`keywords` memakai Info dict, fallback ke `xmp_fields`.

## Payload `outline` (PDF, E2)

```json
{
  "format": "pdf",
  "pages": 4,
  "has_outline": true,
  "count": 5,
  "outline": [
    { "level": 1, "title": "Bab 1 Pendahuluan", "page": 1 },
    { "level": 2, "title": "1.1 Latar Belakang", "page": 1 },
    { "level": 1, "title": "Bab 2 Metode", "page": 2 }
  ]
}
```

- `page` `null` bila target bookmark di luar jangkauan halaman.
- Tanpa bookmark: `has_outline: false`, `count: 0`, `outline: []`, status `ok`, `next` berisi
  saran `doreader text "…" --format md`.

## Payload `tables` (PDF, E3)

```json
{
  "format": "pdf",
  "pages_total": 3,
  "pages": [1, 2, 3],
  "count": 3,
  "out_dir": "D:\\out\\laporan\\tables",
  "tables_json": "D:\\out\\laporan\\tables\\tables.json",
  "tables": [
    {
      "index": 1,
      "page": 1,
      "rows": 3,
      "cols": 2,
      "bbox": [72.0, 60.0, 342.0, 138.0],
      "file": "table-001.csv",
      "merged": false,
      "merged_cells": [],
      "path": "D:\\out\\laporan\\tables\\table-001.csv"
    }
  ]
}
```

- `bbox` dalam point PDF `[x0, y0, x1, y1]` (dibulatkan 2 desimal); `index` 1-based;
  `rows`/`cols` adalah ukuran grid logis.
- `--out DIR` menulis ke `DIR/tables/` (`tables.json` + `table-NNN.csv`). `tables.json`
  memuat objek yang sama dengan `data.tables[]` (termasuk `path` absolut).
- **Sel gabungan**: `merged: true` dan `merged_cells: [{row, col, rowspan, colspan, value}]`
  (0-based). Teks ada di sel kiri-atas; sel yang tercakup berisi string kosong di CSV/JSON
  sehingga kolom tidak bergeser. Selalu ada warning bila sel gabungan/struktur tidak pasti.
- Tanpa tabel: `status: "ok"`, `count: 0`, `tables: []`, warning berisi saran `pages`, dan
  `next` berisi perintah `doreader pages …`.
- Format `md`: ringkasan + tabel Markdown inline + path CSV. Format `csv`: baris CSV tabel
  (multi-tabel dipisah baris kosong). Format `json`: envelope di atas.

## Payload `pages` (PDF, E3)

```json
{
  "format": "pdf",
  "pages_total": 3,
  "pages": [3],
  "dpi": 150,
  "out_dir": "D:\\out\\laporan\\pages",
  "count": 1,
  "files": [
    {
      "page": 3,
      "path": "D:\\out\\laporan\\pages\\page-003.png",
      "width_px": 1240,
      "height_px": 1754,
      "size_bytes": 24603
    }
  ]
}
```

- PNG ditulis langsung ke `--out DIR` (default `<temp>/doreader/<slug>/pages/`), nama
  `page-NNN.png`; `--dpi` default 150, rentang valid 36–600.
- Semua `path` absolut; file PNG valid dan dapat dibuka Pillow.

## Payload `images` (PDF, E3)

```json
{
  "format": "pdf",
  "pages_total": 2,
  "pages": [1, 2],
  "count": 2,
  "out_dir": "D:\\out\\laporan\\images",
  "images_json": "D:\\out\\laporan\\images\\images.json",
  "images": [
    {
      "index": 1,
      "file": "image-001.png",
      "format": "png",
      "width": 120,
      "height": 80,
      "size_bytes": 289,
      "sha256": "ec4cc277…",
      "page": 1,
      "pages": [1, 2],
      "xrefs": [7],
      "path": "D:\\out\\laporan\\images\\image-001.png"
    }
  ]
}
```

- `--out DIR` menulis ke `DIR/images/` (`image-NNN.<ext>` + `images.json`, default
  `<temp>/doreader/<slug>/images/`). `images.json` memuat daftar yang sama dengan
  `data.images[]`.
- Dedupe SHA-256: gambar identik hanya ditulis sekali; `pages[]` mencatat semua halaman
  asal, `page` adalah halaman pertama. Format asli dipertahankan bila memungkinkan.
- Batas: 50 MiB per gambar, 500 gambar unik (kelebihan dilewati + warning).
  `--ocr-images` belum aktif untuk PDF: memberi warning dan gambar tetap diekstrak tanpa OCR.

## Payload `images` (DOCX, E6)

```json
{
  "format": "docx",
  "sections": 1,
  "count": 3,
  "occurrence_count": 5,
  "out_dir": "D:\\out\\laporan\\images",
  "images_json": "D:\\out\\laporan\\images\\images.json",
  "images": [
    {
      "index": 1,
      "file": "image-001.png",
      "format": "png",
      "width": 40,
      "height": 20,
      "size_bytes": 113,
      "sha256": "d554b3cf…",
      "anchor": { "section": 1, "paragraph": 2, "cell_path": [] },
      "alt": "Logo merah",
      "path": "D:\\out\\laporan\\images\\image-001.png",
      "occurrences": [
        {
          "image_index": 1, "file": "image-001.png", "sha256": "d554b3cf…",
          "anchor": { "section": 1, "paragraph": 2, "cell_path": [] },
          "alt": "Logo merah", "duplicate": false,
          "path": "D:\\out\\laporan\\images\\image-001.png", "text": null
        },
        {
          "image_index": 1, "file": "image-001.png", "sha256": "d554b3cf…",
          "anchor": { "section": 1, "paragraph": 4, "cell_path": [] },
          "alt": "Logo merah salinan", "duplicate": true,
          "path": "D:\\out\\laporan\\images\\image-001.png", "text": null
        }
      ],
      "text": null,
      "ocr": null
    }
  ],
  "occurrences": [
    { "image_index": 1, "file": "image-001.png", "sha256": "d554b3cf…",
      "anchor": { "section": 1, "paragraph": 2, "cell_path": [] },
      "alt": "Logo merah", "duplicate": false,
      "path": "D:\\out\\laporan\\images\\image-001.png", "text": null }
  ],
  "embedded_objects": [
    { "type": "chart", "anchor": { "section": 1, "paragraph": 6, "cell_path": [] },
      "name": "Grafik penjualan", "alt": "Grafik penjualan" },
    { "type": "ole", "anchor": { "section": 1, "paragraph": 7, "cell_path": [] },
      "name": null, "alt": null, "prog_id": "Excel.Sheet.12",
      "part": "word/embeddings/oleObject1.bin" },
    { "type": "smartart", "anchor": { "section": 1, "paragraph": 8, "cell_path": [] },
      "name": "Alur proses", "alt": "Alur proses" }
  ],
  "ocr": null
}
```

- `--out DIR` menulis ke `DIR/images/` (`image-NNN.<ext>` + `images.json`, default
  `<temp>/doreader/<slug>/images/`). Nama file deterministik dan ekstensi disanitasi; nama
  internal paket tidak pernah dipakai. Format asli dipertahankan (`jpg`, `png`, `emf`, `wmf`,
  …).
- **Dedupe SHA-256:** `images[]` hanya berisi gambar unik; duplikat menunjuk `file`/`path`
  yang sama dan muncul di `occurrences[]` dengan `duplicate: true` serta anchor/alt sendiri.
  `count` = gambar unik, `occurrence_count` = total kemunculan.
- **Anchor:** `{section (1-based), paragraph (indeks paragraf body global 1-based),
  cell_path}`. `cell_path` kosong untuk body; berisi `{table, row, col}` (0-based) untuk
  gambar di sel tabel (bersarang = beberapa entri). `anchor` pada gambar unik = kemunculan
  pertama. `alt` berasal dari `wp:docPr@descr`/`title`/`name` atau fallback VML; `null` bila
  tidak ada.
- **`images.json`:** `schema_version`, `format: "docx"`, `sections`, `count`,
  `occurrence_count`, `images[]`, `occurrences[]`, `embedded_objects[]`, dan `ocr` bila
  `--ocr-images`. Isinya sama dengan `data` di atas (tanpa `out_dir`/`images_json`).
- **Objek tertanam (FR-54):** `embedded_objects[]` mencatat `{type: "ole"|"chart"|"smartart",
  anchor, name, alt}`; OLE menambahkan `prog_id`/`part`. Tidak ada file objek yang diekstrak
  atau dieksekusi.
- **`--ocr-images` (FR-53):** `ocr` berisi `{enabled: true, available, backend, lang,
  languages}`; bila backend tersedia tiap gambar non-EMF/WMF mendapat `text` dan `ocr:
  {text, confidence, backend, lang}`, dan `occurrences[].text` terisi. Tanpa backend:
  `available: false`, `backend: null`, `text`/`ocr` `null`, warning + `next` berisi
  `pip install -r requirements-ocr.txt`. Kegagalan OCR per gambar menjadi warning.
- **Batas & keamanan:** 50 MiB per gambar, 500 gambar unik; kelebihan dilewati + warning.
  EMF/WMF tetap diekstrak + warning tidak didukung pratinjau/OCR; gambar tertaut eksternal
  tidak diambil (tanpa akses jaringan). DOCX tanpa gambar → `count: 0`, `images_json: null`,
  folder `images/` tidak dibuat. `--pages` pada DOCX → exit 2.

## Payload `ocr` (PDF, E4)

```json
{
  "format": "pdf",
  "backend": "rapidocr",
  "languages": ["id", "en"],
  "lang": "id+en",
  "dpi": 300,
  "pages_total": 3,
  "pages": [1, 2, 3],
  "count": 3,
  "confidence_avg": 0.9891,
  "out_dir": "D:\\out\\scan",
  "ocr_json": "D:\\out\\scan\\ocr.json",
  "cached_pages": 0,
  "computed_pages": 3,
  "pages_detail": [
    {
      "page": 1,
      "source": "ocr",
      "text": "Laporan Hasil Pemeriksaan Tahunan\n…",
      "confidence": 0.9936,
      "backend": "rapidocr",
      "lang": "id+en",
      "cached": false,
      "duration_ms": 1234
    }
  ],
  "text": "<!-- page: 1 -->\n<!-- source: ocr (rapidocr, confidence: 0.99) -->\n…\n<!-- /page -->"
}
```

- `ocr.json` di folder `--out` memuat `schema_version`, `command: "ocr"`, `status`,
  `format: "pdf"`, `source`, `backend`, `languages`, `lang`, `dpi`, `pages_total`,
  `pages_selected`, `count`, `confidence_avg`, `pages[]` (bentuk sama dengan
  `pages_detail`), dan `warnings`. `pages[]` adalah kontrak utama; `duration_ms` dan
  `cached` bersifat non-deterministik/operasional.
- `confidence` per halaman 0–1 atau `null` (untuk `source: "text-layer"` di `read`);
  `confidence_avg` merata-ratakan entri ber-confidence atau `null` bila tidak ada.
- Cache `.ocr-cache.json` berada di folder `--out`; kunci = SHA-256 file + halaman + DPI +
  bahasa + backend. `--force` mengabaikan cache. Run kedua menandai `cached: true` dan
  mengisi `cached_pages`.

## Payload `read` (PDF, E4)

```json
{
  "format": "pdf",
  "bundle_dir": "D:\\out\\laporan",
  "out_dir": "D:\\out\\laporan",
  "pages_total": 3,
  "pages": [1, 2, 3],
  "ocr_mode": "auto",
  "ocr_lang": "id+en",
  "ocr_backend": "rapidocr",
  "ocr_pages": [3],
  "ocr_json": "D:\\out\\laporan\\ocr.json",
  "tables_requested": true,
  "images_requested": false,
  "truncated": false,
  "chars_total": 475,
  "chars_returned": 475,
  "text": "<!-- page: 1 -->\n<!-- source: text-layer -->\n…\n<!-- /page -->\n…",
  "outputs": {
    "bundle": "D:\\out\\laporan",
    "content": "D:\\out\\laporan\\content.md",
    "meta": "D:\\out\\laporan\\meta.json",
    "manifest": "D:\\out\\laporan\\manifest.json",
    "tables_json": "D:\\out\\laporan\\tables\\tables.json",
    "tables": ["D:\\out\\laporan\\tables\\table-001.csv"],
    "images_json": null,
    "images": [],
    "ocr": "D:\\out\\laporan\\ocr.json"
  },
  "counts": { "pages": 3, "tables": 1, "images": 0 },
  "tables": [{ "index": 1, "page": 1, "file": "table-001.csv", "…": "…" }],
  "images": []
}
```

- `read --out DIR` menulis bundle langsung ke `DIR` (default `<temp>/doreader/<slug>`).
  `content.md` selalu lengkap; `data.text` dibatasi `--max-chars` (default 40000) dengan
  penanda `[... terpotong: …]` + saran `doreader text … --pages …` bila terpotong
  (`truncated: true`, `chars_returned == --max-chars`).
- `outputs.tables[]` berisi path absolut CSV; `content.md` memuat rujukan relatif
  `[Tabel N → tables/table-NNN.csv]` dan (bila `--images`) `![Gambar N: hal. P](images/image-NNN.ext)`.
- `manifest.json`: `schema_version`, `command: "read"`, `status`, `source`, `output_dir`,
  `outputs` (identik dengan `data.outputs`), `counts`, `warnings`, `next`.
- `--no-tables`: `tables_requested: false`, `outputs.tables: []`, `outputs.tables_json: null`,
  folder `tables/` tidak dibuat. Tanpa tabel terdeteksi: `status: "ok"`, `counts.tables: 0`,
  warning berisi saran `doreader pages …` + `next`.
- OCR `auto`: hanya halaman `none`/`partial` yang di-OCR. Bila tidak ada yang perlu OCR,
  `ocr_backend: null`, `ocr_pages: []`, `ocr_json: null`, `outputs.ocr: null`, dan tidak ada
  `ocr.json`/`.ocr-cache.json`/penanda sumber. `force`: semua halaman terpilih di-OCR
  (abaikan cache). `never`: tidak memanggil backend, tidak membuat `ocr.json`/cache; halaman
  scan diberi warning.
- Saat OCR berjalan: `ocr.json` mencatat semua halaman terpilih (`source: "text-layer"` atau
  `"ocr"`), `content.md` memuat `<!-- source: text-layer -->` atau
  `<!-- source: ocr (<backend>, confidence: 0.99) -->`, dan `outputs.ocr` berisi path absolut.
  Tanpa backend: `read` tetap exit 0 dengan warning + `pip install -r requirements-ocr.txt`.
- `ocr.json` pada `read`: bentuk sama dengan `ocr` command, dengan `command: "read"`,
  `ocr_mode`, dan `pages_selected` = seluruh halaman terpilih (termasuk `text-layer`).

## Payload DOCX (E5)

### `text` (DOCX)

```json
{
  "format": "docx",
  "tracked_changes": "final",
  "sections": 2,
  "truncated": false,
  "chars_total": 1820,
  "chars_returned": 1820,
  "text": "<!-- section: 1 -->\n\n<!-- header: default -->\nHeader Bagian Satu\n<!-- /header -->\n\n# Laporan Lengkap\n…",
  "headers_footers": [
    {
      "index": 1,
      "title_page": true,
      "headers": {
        "default": {
          "present": true,
          "linked_to_previous": false,
          "part": "word/header1.xml",
          "fields": [],
          "text": "Header Bagian Satu"
        },
        "first": { "present": true, "linked_to_previous": false, "part": "word/header2.xml", "fields": [], "text": "Header Pertama Satu" },
        "even": { "present": true, "linked_to_previous": false, "part": "word/header3.xml", "fields": [], "text": "Header Genap Satu" }
      },
      "footers": {
        "default": {
          "present": true,
          "linked_to_previous": false,
          "part": "word/footer1.xml",
          "fields": ["PAGE", "NUMPAGES"],
          "text": "Halaman {{PAGE}} dari {{NUMPAGES}}"
        }
      }
    }
  ],
  "comments": [
    {
      "id": "0",
      "author": "Budi",
      "date": "2026-01-12T09:00:00Z",
      "date_display": "2026-01-12",
      "initials": "B",
      "text": "Perbaiki angka ini.",
      "anchor": { "section": 1, "paragraph": 16 }
    }
  ],
  "footnotes": [{ "number": 1, "id": "1", "text": "Catatan kaki pertama." }],
  "endnotes": [{ "number": 1, "id": "1", "text": "Catatan akhir pertama." }],
  "tables": [
    { "index": 1, "section": 1, "paragraph": 18, "rows": 4, "cols": 3, "file": "table-001.csv", "header_row": true, "merged": true }
  ]
}
```

- Penanda `content.md`/`text`: `<!-- section: N -->`, `<!-- header: default|first|even -->` /
  `<!-- /header -->`, `<!-- footer: … -->` / `<!-- /footer -->`, `<!-- page break -->`,
  `[Gambar: alt]` atau `[Gambar]` (tanpa `--images`; dengan `--images` menjadi
  `![alt](images/image-NNN.ext)`), `[Objek tertanam: OLE]`, `[Diagram: alt]`,
  `[SmartArt: alt]`, `Footnote [^1]` (rujukan) dan `Footnote [^1]: …`
  (definisi di akhir), `Endnote [^endnote-1]: …`,
  `Komentar (Penulis, YYYY-MM-DD): teks` setelah paragraf jangkar. Objek tertanam hanya
  ditandai, tidak diekstrak/dieksekusi.
- Heading → `#`…`######` (level dibatasi 1–6); daftar bullet `- ` dan bernomor `1. ` dengan
  indentasi dua spasi per level; bold `**…**`, italic `*…*`, keduanya `***…***`;
  hyperlink `[teks](url)` atau `[teks](#anchor)`.
- Tracked changes: default `final` (sisipan diterima, hapusan diabaikan); `--tracked-changes all`
  menampilkan `{+sisipan+}` dan `{-hapusan-}`.
- `headers_footers[]` satu entri per section. `foo.present: false` bila section tidak punya
  part tersebut; `linked_to_previous: true` bila section mewarisi part section sebelumnya
  (teks tetap diisi hasil warisan agar agent tidak perlu merge manual). Field dinormalisasi
  menjadi placeholder `{{PAGE}}`, `{{NUMPAGES}}`, dst. dan tercantum di `fields`.
- `--pages` pada DOCX → exit 2.

### `tables` (DOCX)

```json
{
  "format": "docx",
  "sections": 2,
  "count": 3,
  "out_dir": "D:\\out\\proposal\\tables",
  "tables_json": "D:\\out\\proposal\\tables\\tables.json",
  "tables": [
    {
      "index": 1,
      "section": 1,
      "paragraph": 18,
      "anchor": { "section": 1, "paragraph": 18, "cell_path": [] },
      "rows": 4,
      "cols": 3,
      "file": "table-001.csv",
      "header_row": true,
      "header_rows": [0],
      "merged": true,
      "merged_cells": [
        { "row": 1, "col": 0, "rowspan": 1, "colspan": 2, "value": "Gabungan" },
        { "row": 2, "col": 0, "rowspan": 2, "colspan": 1, "value": "Vertikal" }
      ],
      "nested": false,
      "parent": null,
      "cell": null,
      "path": "D:\\out\\proposal\\tables\\table-001.csv"
    },
    {
      "index": 3,
      "section": 1,
      "paragraph": 20,
      "anchor": {
        "section": 1,
        "paragraph": 20,
        "cell_path": [{ "table": 2, "row": 1, "col": 1 }]
      },
      "rows": 2,
      "cols": 2,
      "file": "table-003.csv",
      "header_row": false,
      "header_rows": [],
      "merged": false,
      "merged_cells": [],
      "nested": true,
      "parent": 2,
      "cell": [1, 1],
      "path": "D:\\out\\proposal\\tables\\table-003.csv"
    }
  ]
}
```

- `tables.json` di `--out/tables/`: `schema_version`, `format: "docx"`, `sections`, `count`,
  `notes`, `tables[]` (entri sama dengan `data.tables[]`, termasuk `path` absolut).
- `gridSpan` (horizontal) dan `vMerge` (vertikal) direpresentasikan eksplisit di
  `merged_cells` 0-based; teks disimpan di sel kiri-atas, sel tercakup dikosongkan di
  CSV/JSON sehingga jumlah kolom logis tetap. Selalu ada warning bila tabel punya sel
  gabungan. Tabel bersarang menjadi entri terpisah dengan `nested: true`, `parent` (indeks
  tabel induk), `cell: [row, col]`, dan `anchor.cell_path`; sel induk merujuk `[Tabel N]`.
- `header_row`/`header_rows` berasal dari `w:tblHeader`. `paragraph` adalah indeks paragraf
  body global 1-based.
- DOCX tanpa tabel → `count: 0`, `tables: []`, `tables.json` tetap ditulis, tanpa warning;
  `--format md` mencetak "Tidak ada tabel pada dokumen DOCX ini." `--pages` pada DOCX → exit 2.

### `metadata` (DOCX)

```json
{
  "format": "docx",
  "title": "Laporan Lengkap Sintetis",
  "subject": "Uji Epic E5",
  "creator": "Tim Doreader",
  "keywords": "laporan, uji, docx",
  "created": "2026-01-12T09:00:00Z",
  "modified": "2026-01-13T10:30:00Z",
  "last_modified_by": "Budi",
  "revision": "3",
  "company": "PT Sintetis Nusantara",
  "application": "Microsoft Macintosh Word",
  "app_version": "16.0000",
  "category": "Pengujian",
  "description": "Fixture DOCX lengkap untuk pengujian E5.",
  "content_status": null,
  "last_printed": null,
  "core": { "title": "…", "subject": "…", "creator": "…", "keywords": "…", "description": "…", "category": "…", "created": "…", "modified": "…", "last_modified_by": "…", "revision": "3", "last_printed": null, "content_status": null },
  "app": { "company": "…", "application": "…", "app_version": "…", "pages": 1, "words": 1, "manager": null },
  "custom": { "Departemen": "Keuangan", "Tingkat": "Rahasia", "Revisi": 7 }
}
```

- Core props: `title`, `subject`, `creator`, `keywords`, `created`, `modified`,
  `last_modified_by`, `revision` (+ `category`, `description`, `content_status`,
  `last_printed`). App props: `company`, `application` (+ `app_version`, statistik &
  metadata lain di `app`). Custom props: `custom` dengan tipe dipertahankan (string,
  integer, float, boolean, null). Field yang tidak ada bernilai `null`; `custom` kosong `{}`.

### `outline` (DOCX)

```json
{
  "format": "docx",
  "sections": 2,
  "has_outline": true,
  "count": 3,
  "outline": [
    { "level": 1, "title": "Laporan Lengkap" },
    { "level": 2, "title": "Heading dari Outline" },
    { "level": 1, "title": "Bab Dua" }
  ]
}
```

- Heading dideteksi dari style heading (termasuk `basedOn`) atau `w:outlineLvl`; level
  dibatasi 1–6. Tanpa heading: `has_outline: false`, `count: 0`, `outline: []`, status `ok`,
  `next` berisi saran `doreader text`.

### `read` (DOCX)

```json
{
  "format": "docx",
  "bundle_dir": "D:\\out\\proposal",
  "out_dir": "D:\\out\\proposal",
  "sections": 2,
  "tracked_changes": "final",
  "tables_requested": true,
  "images_requested": false,
  "truncated": false,
  "chars_total": 1820,
  "chars_returned": 1820,
  "text": "<!-- section: 1 -->\n…",
  "outputs": {
    "bundle": "D:\\out\\proposal",
    "content": "D:\\out\\proposal\\content.md",
    "meta": "D:\\out\\proposal\\meta.json",
    "manifest": "D:\\out\\proposal\\manifest.json",
    "tables_json": "D:\\out\\proposal\\tables\\tables.json",
    "tables": ["D:\\out\\proposal\\tables\\table-001.csv", "D:\\out\\proposal\\tables\\table-002.csv", "D:\\out\\proposal\\tables\\table-003.csv"],
    "images_json": null,
    "images": [],
    "ocr": null
  },
  "counts": {
    "sections": 2, "tables": 3, "images": 0, "footnotes": 1,
    "endnotes": 1, "comments": 1, "headers": 5, "footers": 1
  },
  "tables": [{ "index": 1, "section": 1, "file": "table-001.csv", "…": "…" }],
  "headers_footers": [{ "index": 1, "headers": {}, "footers": {}, "…": "…" }],
  "comments": [],
  "footnotes": [],
  "endnotes": [],
  "images": [],
  "image_occurrences": [],
  "embedded_objects": []
}
```

- `content.md` memuat teks berurutan dengan penanda section/header/footer, rujukan relatif
  `[Tabel N → tables/table-NNN.csv]` (atau tabel Markdown inline bila `--no-tables`),
  `Footnote [^1]`, dan komentar. `data.text` dibatasi `--max-chars`; `content.md` selalu
  lengkap.
- **Gambar (E6):** tanpa `--images`, gambar tetap `[Gambar: alt]`, `counts.images: 0`,
  `outputs.images: []`, `outputs.images_json: null`, `images: []`, dan folder `images/`
  tidak dibuat. Dengan `--images`, setiap kemunculan ditulis inline
  `![alt](images/image-NNN.ext)` di posisi aslinya (gambar di dalam sel tabel ditandai
  setelah blok tabel); `images[]` berisi `{index, file, format, width, height, size_bytes,
  sha256, anchor, alt, path, occurrences[], text, ocr}`, `image_occurrences[]` berisi semua
  kemunculan (duplikat menunjuk file yang sama), `embedded_objects[]` mencatat OLE/chart/
  SmartArt, `counts.images` = gambar unik, dan `images/images.json` berisi payload DOCX
  seperti perintah `images` (tanpa field `out_dir`/`images_json`).
- `manifest.json`: `schema_version`, `command: "read"`, `status`, `source`, `output_dir`,
  `outputs`, `counts`, `warnings`, `next`, ditambah field DOCX `tracked_changes`,
  `headers_footers`, `comments`, `footnotes`, `endnotes`, dan (bila `--images`) `images`,
  `image_occurrences`, `embedded_objects`.
- `meta.json` = payload `metadata` DOCX. `tables/tables.json` + CSV ditulis bila `--tables`
  (default); `--no-tables` tidak membuat folder `tables/`. `images/images.json` + gambar
  ditulis hanya bila `--images` dan dokumen punya gambar.
- Tanpa tabel/gambar/header: sukses, `tables: []`, `counts` bernilai 0, tanpa warning.
  `--pages` pada DOCX → exit 2.

## Payload `batch` (E7)

`--format json` mengembalikan envelope dengan `source: null` dan `data` = isi
`<out>/manifest.json` yang sama persis. `--format md` mencetak ringkasan + baris status per file.

```json
{
  "schema_version": "1.0",
  "command": "batch",
  "status": "partial",
  "out_dir": "D:\\out\\batch",
  "manifest": "D:\\out\\batch\\manifest.json",
  "tasks": ["text", "tables", "metadata"],
  "totals": { "total": 4, "ok": 2, "failed": 1, "skipped": 1, "duration_ms": 2282 },
  "summary": {
    "total": 4, "ok": 2, "failed": 1, "skipped": 1,
    "tasks": ["text", "tables", "metadata"], "status": "partial", "duration_ms": 2282
  },
  "files": [
    {
      "input": "D:\\docs\\corrupt.pdf",
      "slug": "corrupt",
      "format": "pdf",
      "status": "failed",
      "outputs": {},
      "warnings": [],
      "error": {
        "code": 3,
        "message": "PDF rusak dan tidak dapat dipulihkan: corrupt.pdf",
        "hint": "Minta salinan file yang utuh …",
        "next": ["doreader doctor"],
        "details": { "format": "pdf", "path": "D:\\docs\\corrupt.pdf", "reason": "corrupt" }
      },
      "duration_ms": 561
    },
    {
      "input": "D:\\docs\\notes.txt",
      "slug": "notes",
      "format": "text",
      "status": "skipped",
      "outputs": {},
      "warnings": ["Format 'text' (teks biasa) tidak didukung; file dilewati."],
      "error": null,
      "duration_ms": 7
    },
    {
      "input": "D:\\docs\\sample.pdf",
      "slug": "sample-2",
      "format": "pdf",
      "status": "ok",
      "outputs": {
        "bundle": "D:\\out\\batch\\sample-2",
        "content": "D:\\out\\batch\\sample-2\\content.md",
        "meta": "D:\\out\\batch\\sample-2\\meta.json",
        "manifest": "D:\\out\\batch\\sample-2\\manifest.json",
        "tables_json": "D:\\out\\batch\\sample-2\\tables\\tables.json",
        "tables": ["D:\\out\\batch\\sample-2\\tables\\table-001.csv"],
        "images_json": null,
        "images": [],
        "ocr": null
      },
      "warnings": [],
      "error": null,
      "duration_ms": 985
    }
  ],
  "errors": [
    {
      "input": "D:\\docs\\corrupt.pdf",
      "slug": "corrupt",
      "code": 3,
      "message": "PDF rusak dan tidak dapat dipulihkan: corrupt.pdf",
      "hint": "Minta salinan file yang utuh …",
      "next": ["doreader doctor"],
      "details": { "format": "pdf", "path": "D:\\docs\\corrupt.pdf", "reason": "corrupt" }
    }
  ],
  "warnings": [],
  "next": ["doreader doctor", "doreader batch … --resume --format json"]
}
```

- `files[]` selalu terurut deterministik berdasarkan `input` (path absolut). `slug` unik &
  deterministik; nama bentrok mendapat sufiks `-2`, `-3`, … . `format` adalah format hasil
  deteksi isi (`pdf`/`docx`/format tak didukung seperti `text`, `empty`, `doc`); `null` bila
  deteksi gagal.
- `status` per file: `ok` (bundle selesai), `failed` (error terstruktur di `files[].error`),
  `skipped` (format tak didukung, atau tidak diproses karena `--fail-fast`). `errors[]`
  merangkum semua entri `failed` (bentuk sama dengan objek error envelope + `input`/`slug`).
- Setiap bundle `ok` ada di `<out>/<slug>/` dan sama bentuknya dengan bundle `read` (lihat
  bagian berikut): `manifest.json`, `meta.json`, `content.md`, `tables/`, `images/`, `ocr.json`
  sesuai `--tasks`. `outputs` per file identik dengan `outputs` manifest `read` di bundle itu;
  `failed`/`skipped` → `{}`.
- `totals` = hitungan status + `duration_ms` wall-clock batch; `summary` = ringkasan yang juga
  dicetak ke stdout (md). Field `duration_ms` (per file, totals, summary) non-deterministik dan
  dikecualikan saat membandingkan artefak `--jobs 1` vs `--jobs N`.
- `status` batch = `partial` bila `totals.failed > 0` (exit 4), selain itu `ok` (exit 0).
  Batch hanya sukses sebagian tetap menulis manifest lengkap dan bundle file yang berhasil.
- `--resume` memakai ulang entri `status: "ok"` dari manifest lama (slug & output tetap) dan
  memproses ulang entri `failed`/`skipped`/baru; bila `tasks` berbeda atau manifest lama tidak
  valid, semua diproses ulang + warning di `warnings`.

## Struktur bundle (E4/E6/E7: `read` PDF & DOCX, `batch`)

```
<out>/                          # untuk read: bundle itu sendiri; untuk batch: root output
├── manifest.json               # batch: manifest batch; read: manifest bundle
├── <slug>/                     # batch: bundle per file (bentuknya sama dengan bundle read)
│   ├── manifest.json
│   ├── meta.json
│   ├── content.md
│   ├── ocr.json, .ocr-cache.json          (hanya bila pipeline OCR dijalankan)
│   ├── tables/tables.json, table-001.csv, …
│   ├── images/images.json, image-001.png, … (hanya bila --tasks images / --images)
│   └── pages/page-003.png                 (hanya bila render diminta)
```

Penanda di `content.md`: `<!-- page: N -->` … `<!-- /page -->` (PDF), `<!-- source: text-layer -->`
atau `<!-- source: ocr (backend, confidence: 0.99) -->` (PDF, saat OCR berjalan),
`<!-- section: N -->`, `<!-- header: default|first|even -->` … `<!-- /header -->`,
`<!-- footer: default|first|even -->` … `<!-- /footer -->`, `<!-- page break -->`,
rujukan `[Tabel 1 → tables/table-001.csv]`, `![Gambar 1: hal. 1](images/image-001.png)` (PDF)
atau `![alt](images/image-001.png)` (DOCX dengan `--images`) / `[Gambar: alt]` (DOCX tanpa
`--images`), `[Objek tertanam: OLE]`, `[Diagram: alt]`, `[SmartArt: alt]`, `Footnote [^1]`,
`Endnote [^endnote-1]`, `Komentar (Nama, tanggal): ...`.

Field non-deterministik (`generated_at`, `duration_ms`) dikecualikan dari pengujian golden.
