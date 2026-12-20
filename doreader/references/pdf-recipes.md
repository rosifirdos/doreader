# Resep PDF (target E2–E4)

> Status: **E2 selesai untuk `inspect` (PDF), `metadata`, `outline`, dan `text`**. Resep
> `read`, `tables`, `pages`, `images`, dan `ocr` adalah target epic berikutnya dan saat ini
> mengembalikan exit code 5.

## Melihat isi sekilas

```bash
doreader inspect "laporan.pdf" --format json
doreader metadata "laporan.pdf" --format json
doreader outline "laporan.pdf"
```

`inspect` melaporkan `text_layer`, `pages_without_text`, `garbled`, dan `recommended`
(`read`/`ocr`/`password`). PDF terenkripsi: tambahkan `--password "…"` (untuk `inspect`,
`text`, `metadata`, `outline`).

## Membaca dokumen kecil–sedang (target E3–E7)

```bash
doreader read "laporan.pdf" --out "laporan-out" --tables --format json
```

Ikuti `content.md` yang dicetak (dibatasi `--max-chars`, default 40000). Artefak lengkap ada di
folder output. Sementara `read` belum tersedia, ambil isi dengan `doreader text`.

## Hanya bagian tertentu

```bash
doreader text "kontrak.pdf" --pages 10-20 --mode layout
doreader text "kontrak.pdf" --pages 3,5,8 --mode plain --max-chars 8000
doreader text "kontrak.pdf" --format md          # semua halaman, penanda <!-- page: N -->
```

Urutan halaman mengikuti permintaan (mis. `--pages 5,2` → halaman 5 lalu 2). Bila keluaran
terpotong `--max-chars`, ikuti penanda `[... terpotong: …]` dan perintah `--pages` lanjutan.

## Tabel (target E3)

```bash
doreader tables "laporan.pdf" --format csv --out "laporan-out"
```

## PDF hasil scan

```bash
doreader inspect "scan.pdf" --format json      # cek text_layer / recommended
doreader read "scan.pdf" --out "scan-out" --ocr auto --lang id+en   # target E4
# bila OCR belum terpasang (exit 5):
pip install -r requirements-ocr.txt            # sampaikan ke pengguna, jangan auto-install
# fallback visual (target E3):
doreader pages "scan.pdf" --pages 1-3 --dpi 150 --out "scan-out/pages"
```

Di E2, `inspect` sudah memberi warning halaman tanpa lapisan teks + saran `--ocr auto`;
`text` tetap menandai halaman kosong dengan `<!-- page: N -->` / `<!-- /page -->`.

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

Lalu baca PNG halaman secara visual dengan kemampuan vision.
