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
  `--ocr-images` belum aktif: memberi warning dan gambar tetap diekstrak tanpa OCR.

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

## Struktur bundle (E4: `read` PDF)

```
<out>/
├── manifest.json
├── meta.json
├── content.md
├── ocr.json, .ocr-cache.json              (hanya bila pipeline OCR dijalankan)
├── tables/tables.json, table-001.csv, …
├── images/images.json, image-001.png, …   (hanya bila --images)
└── pages/page-003.png                     (hanya bila render diminta)
```

Penanda di `content.md`: `<!-- page: N -->` … `<!-- /page -->` (PDF), `<!-- source: text-layer -->`
atau `<!-- source: ocr (backend, confidence: 0.99) -->` (PDF, saat OCR berjalan),
`<!-- section: N -->`, `<!-- header: default -->`, `<!-- footer: default -->` (DOCX, E5+),
rujukan `[Tabel 1 → tables/table-001.csv]`, `![Gambar 1: hal. 1](images/image-001.png)`,
`Footnote [^1]`, `Komentar (Nama, tanggal): ...` (DOCX, E6).

Field non-deterministik (`generated_at`, `duration_ms`) dikecualikan dari pengujian golden.
