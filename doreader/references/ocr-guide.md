# Panduan OCR

Panduan ini menjelaskan kapan OCR diperlukan, cara memasang backend, bahasa yang didukung,
mode `--ocr`, pembacaan confidence, cache, dan batasan.

## Kapan OCR diperlukan

- `inspect` melaporkan `text_layer: "none"` (halaman tanpa teks) atau `"partial"` (teks
  sangat sedikit dibanding gambar besar), atau daftar `pages_without_text` /
  `pages_partial_text` tidak kosong.
- PDF hybrid: sebagian halaman bertext-layer normal, sebagian hasil scan. `read --ocr auto`
  hanya memproses halaman `none`/`partial`.
- Teks terdeteksi rusak/garbled (`garbled: true`): `read` memberi warning dan menyarankan
  `--ocr force`; mode `auto` tidak otomatis meng-OCR halaman yang punya text layer penuh.
- `images --ocr-images` aktif untuk **DOCX**: gambar diekstrak lalu di-OCR dengan
  backend OCR yang tersedia; hasil masuk ke `text`/`ocr` di `images.json`. Tanpa backend: exit 0 + warning +
  `pip install -r requirements-ocr.txt`. Untuk **PDF**, `--ocr-images` masih memberi warning
  (gambar diekstrak tanpa OCR); gunakan `doreader ocr` pada halaman PDF terkait atau
  `doreader pages` lalu baca PNG secara visual.

## Instalasi (manual, oleh pengguna)

```bash
pip install -r requirements-ocr.txt      # backend default: RapidOCR (pip-only, offline)
```

Skill **tidak pernah** menginstal dependensi otomatis dan tidak mengakses jaringan saat OCR.
Bila backend tidak tersedia:

- `doreader ocr …` → error terstruktur **exit code 5**, `error.hint` berisi perintah instalasi
  di atas dan saran `doreader doctor`.
- `doreader read …` → tetap **exit 0**; halaman bertext-layer tetap diekstrak, halaman yang
  memerlukan OCR diberi warning + `next` berisi perintah instalasi.
- Fallback visual tanpa backend: `doreader pages "<file>" --pages … --dpi 150` lalu baca PNG.

## Backend

Urutan pemilihan: **RapidOCR** (default) → **Tesseract** (opsional, bila terpasang).

| Backend | Paket | Status | Catatan |
|---|---|---|---|
| RapidOCR | `rapidocr-onnxruntime` | default | offline, pip-only, model ONNX dibundel, tanpa binary sistem |
| Tesseract | `pytesseract` + binary `tesseract` | opsional | butuh binary sistem `tesseract` + data bahasa (mis. `ind`, `eng`) |

`doreader doctor --format json` melaporkan `ocr.available`, `ocr.default_backend`, dan
`ocr.backends[]` berisi `name`, `dist`, `installed`, `usable`, `is_default`, `languages`
(plus `binary` untuk Tesseract). RapidOCR melaporkan bahasa kanonik `["id", "en"]`;
Tesseract melaporkan kode bahasa tessdata yang terpasang (mis. `["eng", "ind"]`).

Override untuk pengujian/diagnostik: variabel lingkungan
`DOREADER_OCR_BACKEND=auto|rapidocr|tesseract|none` (nilai `off`, `disabled`, `0` juga
dianggap `none`). Nilai `none` membuat CLI berperilaku seolah tidak ada backend tanpa
meng-uninstall paket. Nilai lain yang tidak dikenal → exit 2.

## Bahasa

- Default `--lang id+en` (Indonesia + Inggris).
- Format: kode bahasa dipisah `+`; urutan duplikat dinormalisasi, mis. `id+id+en` → `id+en`.
- Kode kanonik: `id`, `en` (alias `ind`/`in` → `id`, `eng` → `en`).
- Bahasa yang tidak didukung backend → exit 2 dengan `error.details.supported` dan `hint`.
- Backend RapidOCR memakai model Latin yang sama untuk `id`/`en`; memilih `id`, `en`, atau
  `id+en` mengatur metadata bahasa dan filter validasi, bukan mengganti model.
- Akurasi sangat bergantung pada kualitas scan: 300 DPI, tegak, kontras baik, teks Latin
  cetak. Tulisan tangan, halaman miring/terbalik, tabel rapat, atau aksara non-Latin dapat
  menurunkan hasil secara signifikan.

## Perintah `ocr`

```bash
doreader ocr "scan.pdf" --out scan-out --format json
doreader ocr "scan.pdf" --pages 1-2 --lang id --dpi 300 --out scan-out --format md
doreader ocr "scan.pdf" --pages 3 --force --out scan-out
```

| Opsi | Default | Keterangan |
|---|---|---|
| `--pages RANGE` | semua | Halaman yang di-OCR (`1,3-5`; 1-based, urutan dipertahankan) |
| `--lang LANGS` | `id+en` | Bahasa OCR (`id`, `en`, `id+en`, alias `ind`/`eng`) |
| `--out DIR` | temp | Folder output untuk `ocr.json` dan `.ocr-cache.json` |
| `--force` | nonaktif | Abaikan cache, OCR ulang halaman terpilih |
| `--dpi N` | 300 | Resolusi render halaman sebelum OCR (bilangan bulat 72–600) |
| `--password PW` | — | Password PDF terenkripsi (tidak pernah ditulis ke log/artefak) |

Keluaran: `ocr.json` di folder `--out` dengan `schema_version`, `format`, `source`, `backend`,
`languages`, `lang`, `dpi`, `pages_total`, `pages_selected`, `count`, `confidence_avg`, dan
`pages[]` berisi `{page, source: "ocr", text, confidence, backend, lang, cached, duration_ms}`.
Data JSON perintah juga memuat `text` (Markdown berpenanda halaman + sumber), `pages_detail`,
`cached_pages`, `computed_pages`, `out_dir`, dan `ocr_json`. Markdown menampilkan ringkasan
backend/bahasa/DPI/confidence dan blok halaman.

## Mode `--ocr` pada `read`

- `auto` (default): OCR hanya halaman terpilih yang `text_layer`-nya `none` atau `partial`.
  Halaman bertext-layer penuh diambil dari text layer. Bila tidak ada halaman yang perlu OCR,
  backend tidak diprobe dan `ocr.json`, `.ocr-cache.json`, serta penanda `<!-- source: … -->`
  tidak dibuat.
- `force`: render dan OCR **semua** halaman terpilih (mengabaikan cache), lalu hasil OCR
  menggantikan teks halaman di `content.md` dan dicatat sebagai `source: "ocr"` di `ocr.json`.
- `never`: tidak pernah memilih, mengimpor, atau memanggil backend. Halaman tanpa lapisan teks
  memunculkan warning (bukan diam-diam kosong); tidak ada `ocr.json` maupun cache.

Saat pipeline OCR berjalan (mode `auto`/`force` dengan backend tersedia), `read` menulis:

- `ocr.json` di folder bundle: setiap halaman terpilih punya entri `source: "text-layer"`
  (confidence `null`) atau `source: "ocr"` (ada `confidence`, `backend`, `lang`);
  field `ocr_mode` mencatat mode yang dipakai.
- Penanda sumber di `content.md` tepat setelah `<!-- page: N -->`:
  `<!-- source: text-layer -->` atau
  `<!-- source: ocr (<backend>, confidence: 0.99) -->`.
- `outputs.ocr` (dan `data.ocr_json`) berisi path absolut `ocr.json`; `data.ocr_pages`
  mencantumkan nomor halaman yang berasal dari OCR.

## Confidence & fallback

- `confidence` adalah skor rata-rata backend (0–1), bukan probabilitas terkalibrasi.
  RapidOCR merata-ratakan skor baris; Tesseract merata-ratakan confidence kata / 100.
- Di bawah ambang `0.6` (`LOW_CONFIDENCE_THRESHOLD`), atau bila OCR tidak menemukan teks,
  `warning` ditambahkan dan `next` menyarankan `doreader pages … --dpi 150` untuk verifikasi
  visual. Periksa ulang angka, nama, dan tanggal penting secara manual.
- Layout ekstrem (tabel tanpa garis, multi-kolom rumit, stempel/tanda tangan): render halaman
  dengan `doreader pages` lalu baca PNG secara visual.

## Cache OCR

- Disimpan di dalam folder output sebagai `.ocr-cache.json` (tidak pernah ditulis di luar
  `--out`).
- Kunci cache = hash SHA-256 dari `v1|<sha256 file>|<nomor halaman>|<dpi>|<lang>|<backend>`
  (dipotong 32 hex). Perubahan file, halaman, DPI, bahasa, atau backend otomatis memicu OCR
  ulang.
- Run kedua dengan halaman dan parameter sama memakai cache: `cached: true` pada entri,
  `cached_pages` bertambah, `computed_pages` menjadi 0. `--force` (pada `ocr`) atau
  `--ocr force` (pada `read`) melewati cache dan menulis ulang entri.
- Cache bersifat lokal dan dapat dihapus kapan saja; file ini tidak memuat password.

## Batasan & privasi

- Pemrosesan sepenuhnya lokal/offline; tidak ada telemetry atau unggah dokumen.
- OCR halaman PDF memakai rasterisasi PyMuPDF + Pillow. `--ocr-images` pada `images`
  mendukung gambar DOCX (EMF/WMF dilewati); `--ocr-images` untuk gambar PDF masih warning.
- Hanya kode bahasa Latin `id`/`en` yang dijamin; `pytesseract` tetap memerlukan binary dan
  data bahasa Tesseract yang sesuai.
- Error terstruktur: tanpa backend → exit 5; argumen (`--dpi`, `--lang`, `--pages`) salah →
  exit 2; PDF rusak/terenkripsi tanpa password atau salah password → exit 3.
