# Resep PDF

> Status: semua perintah PDF aktif — `inspect`, `metadata`, `outline`, `text`, `read`,
> `tables`, `pages`, `images`, dan `ocr` (RapidOCR default / Tesseract opsional).

## Melihat isi sekilas

```bash
doreader inspect "laporan.pdf" --format json
doreader metadata "laporan.pdf" --format json
doreader outline "laporan.pdf"
```

`inspect` melaporkan `text_layer`, `pages_without_text`, `garbled`, dan `recommended`
(`read`/`ocr`/`password`). PDF terenkripsi: tambahkan `--password "…"` (berlaku untuk semua
perintah PDF: `inspect`, `read`, `text`, `tables`, `metadata`, `outline`, `images`, `pages`).

## Membaca dokumen kecil–sedang (PDF)

```bash
doreader read "laporan.pdf" --out "laporan-out" --tables --format json
```

`read` mencetak ringkasan + isi `content.md` (dibatasi `--max-chars`, default 40000) dan
menulis bundle lengkap di `--out`: `content.md`, `meta.json`, `manifest.json`,
`tables/` (`tables.json` + `table-NNN.csv`), opsional `images/` (`--images`). Ikuti rujukan
`[Tabel N → tables/table-NNN.csv]` di `content.md`; daftar path absolut ada di
`manifest.json` (`outputs`). Bila teks terpotong, ikuti penanda `[... terpotong: …]`.
`--no-tables` melewati ekstraksi tabel.

## Hanya bagian tertentu

```bash
doreader text "kontrak.pdf" --pages 10-20 --mode layout
doreader text "kontrak.pdf" --pages 3,5,8 --mode plain --max-chars 8000
doreader text "kontrak.pdf" --format md          # semua halaman, penanda <!-- page: N -->
```

Urutan halaman mengikuti permintaan (mis. `--pages 5,2` → halaman 5 lalu 2). Bila keluaran
terpotong `--max-chars`, ikuti penanda `[... terpotong: …]` dan perintah `--pages` lanjutan.

## Tabel (PDF)

```bash
doreader tables "laporan.pdf" --format csv --out "laporan-out"   # CSV di laporan-out/tables/
doreader tables "laporan.pdf" --pages 2-4 --format json           # metadata + sel + merged_cells
doreader tables "laporan.pdf" --format md                         # tabel Markdown inline
```

`--out DIR` menulis `DIR/tables/table-NNN.csv` + `DIR/tables/tables.json` (halaman, indeks,
baris, kolom, bbox, path, `merged_cells`). Sel gabungan: teks di sel kiri-atas, sel tercakup
kosong, ada warning + catatan di `tables.json`. Bila tidak ada tabel: status `ok`, daftar
kosong, warning + saran `doreader pages …` untuk pemeriksaan visual.

## Gambar tertanam (PDF)

```bash
doreader images "laporan.pdf" --out "laporan-out" --format json
```

Menulis `laporan-out/images/image-NNN.<ext>` (format asli bila memungkinkan) +
`images.json` (halaman asal, dimensi, format, ukuran byte, sha256, path). Gambar identik
di-dedupe berdasarkan SHA-256 dan semua halaman asal dicatat di `pages[]`. `--pages`
membatasi halaman yang dipindai.

## PDF hasil scan

```bash
doreader inspect "scan.pdf" --format json      # cek text_layer / recommended
doreader read "scan.pdf" --out "scan-out" --ocr auto --lang id+en
doreader ocr "scan.pdf" --pages 1-3 --lang id+en --out "scan-out" --format json
# fallback visual (tanpa backend OCR atau untuk verifikasi):
doreader pages "scan.pdf" --pages 1-3 --dpi 150 --out "scan-out/pages"
```

`read --ocr auto` meng-OCR halaman `none`/`partial`, mencatat sumber tiap halaman di `ocr.json`
dan `<!-- source: … -->`; halaman bertext-layer tetap diambil dari lapisan teks. Tanpa backend
OCR: `read` tetap sukses untuk halaman bertext-layer + warning berisi perintah instalasi,
sedangkan `ocr` eksplisit → exit 5. Lihat `references/ocr-guide.md` untuk bahasa, confidence,
cache, dan batasan.

## PDF terenkripsi

```bash
doreader text "rahasia.pdf" --pages 1-2 --password "…" --format json
```

Password salah atau tidak diberikan → exit 3 dengan pesan jelas. Khusus `inspect`: tanpa
password → status `ok` dengan `locked: true` dan `recommended: "password"`; password salah →
exit 3. Jangan pernah menulis password ke manifest, log, atau balasan.

## PDF rusak / teks garbled

```bash
doreader inspect "rusak-ringan.pdf" --format json   # repaired: true + warning
doreader text "rusak-ringan.pdf" --format json      # tetap diekstrak
doreader text "rusak-total.pdf" --format json       # exit 3 terstruktur
doreader text "garbled.pdf" --format json           # warning garbled + saran OCR
```

## Layout ekstrem

```bash
doreader pages "poster.pdf" --pages 1 --dpi 150 --out "poster-out/pages"
```

Menulis `page-001.png` (default 150 DPI; rentang valid 36–600) dan mencetak path absolut +
dimensi piksel. Lalu baca PNG halaman secara visual dengan kemampuan vision.
