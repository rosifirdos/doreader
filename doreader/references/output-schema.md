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

## Payload `inspect` (E1: deteksi format)

Satu path:

```json
{
  "path": "D:\\docs\\scan.pdf",
  "format": "pdf",
  "format_label": "PDF",
  "supported": true,
  "size_bytes": 2150044,
  "sha256": "9f2c…",
  "extension": ".pdf",
  "extension_ok": true
}
```

Beberapa path: `{ "files": [ ... ], "total": 3, "supported": 2, "failed": 1 }` dengan status
`partial` dan exit 4 bila ada kegagalan. E2/E5 akan menambah `pages`, `encrypted`,
`text_layer`, `pages_without_text`, `has_outline`, `metadata`, `recommended`.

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
