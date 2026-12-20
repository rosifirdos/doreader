# Skema output `doreader`

Dokumen ini menjelaskan kontrak output. Skema JSON mesin untuk envelope ada di
`tests/schema/envelope.schema.json` pada repo pengembangan.

## Envelope JSON (semua perintah `--format json`)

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
terpasang; kekurangan dilaporkan lewat `warnings` dan `next`.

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
- DOCX: hanya field deteksi E1 (struktur DOCX di E5).
- Beberapa path: `{ "files": [ ... ], "total": 3, "supported": 2, "failed": 1 }` dengan status
  `partial` dan exit 4 bila ada kegagalan; item PDF yang gagal memuat `error`.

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

## Struktur bundle (target E2–E7)

```
<out>/<slug>/
├── manifest.json
├── meta.json
├── content.md
├── tables/tables.json, table-001.csv, …
├── images/images.json, image-001.png, …
├── pages/page-003.png        (hanya bila render diminta)
└── ocr.json                  (hanya bila OCR dijalankan)
```

Penanda di `content.md`: `<!-- page: N -->` … `<!-- /page -->` (PDF), `<!-- section: N -->`,
`<!-- header: default -->`, `<!-- footer: default -->` (DOCX), rujukan `[Tabel 1 → tables/table-001.csv]`,
`![Gambar 1: alt](images/image-001.png)`, `Footnote [^1]`, `Komentar (Nama, tanggal): ...`.

Field non-deterministik (`generated_at`, `duration_ms`) dikecualikan dari pengujian golden.
