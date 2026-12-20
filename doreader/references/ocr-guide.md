# Panduan OCR (target E4)

> Kerangka referensi (E1). Detail backend dan pembacaan confidence dilengkapi di E4.

## Kapan OCR diperlukan

- PDF hasil scan: `inspect` melaporkan `text_layer` `none`/`partial` atau halaman tanpa teks.
- Gambar di dalam DOCX yang berisi teks (opsional lewat `--ocr-images`).

## Instalasi (manual, oleh pengguna)

```bash
pip install -r requirements-ocr.txt      # backend default: RapidOCR (pip-only, offline)
```

Skill **tidak** menginstal dependensi otomatis. Bila OCR tidak tersedia, perintah `ocr`/`read`
yang membutuhkannya mengembalikan exit code 5 beserta perintah instalasi di `hint`.

## Backend

| Backend | Paket | Status | Catatan |
|---|---|---|---|
| RapidOCR | `rapidocr-onnxruntime` | default | offline, pip-only, tanpa binary sistem |
| Tesseract | `pytesseract` + binary `tesseract` | opsional | butuh binary sistem terpasang terpisah |

`doreader doctor --format json` melaporkan `ocr.available`, `ocr.backends[]` (`installed`,
`usable`, `languages`).

## Bahasa

- Default `--lang id+en` (Indonesia + Inggris).
- Format: kode bahasa dipisah `+`, mis. `id+en`.

## Mode `--ocr`

- `auto` (default `read`): OCR hanya halaman yang tidak punya text layer.
- `force`: OCR semua halaman terpilih, abaikan cache.
- `never`: jangan OCR; halaman scan diberi peringatan, tidak pernah diam-diam kosong.

## Confidence & fallback

- `ocr.json` mencatat teks, confidence, dan sumber per halaman (target E4).
- Bila confidence rendah atau layout ekstrem, render halaman dengan `doreader pages` lalu baca
  PNG secara visual.
