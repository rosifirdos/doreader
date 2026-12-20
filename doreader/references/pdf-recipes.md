# Resep PDF (target E2–E4)

> Kerangka referensi (E1). Resep di bawah adalah kontrak yang akan dipenuhi epic E2–E4.

## Melihat isi sekilas

```bash
doreader inspect "laporan.pdf" --format json
doreader metadata "laporan.pdf" --format json
doreader outline "laporan.pdf"
```

## Membaca dokumen kecil–sedang

```bash
doreader read "laporan.pdf" --out "laporan-out" --tables --format json
```

Ikuti `content.md` yang dicetak (dibatasi `--max-chars`, default 40000). Artefak lengkap ada di
folder output.

## Hanya bagian tertentu

```bash
doreader text "kontrak.pdf" --pages 10-20 --mode layout
doreader text "kontrak.pdf" --pages 3,5,8 --mode plain --max-chars 8000
```

## Tabel

```bash
doreader tables "laporan.pdf" --format csv --out "laporan-out"
```

## PDF hasil scan

```bash
doreader inspect "scan.pdf" --format json      # cek text_layer / recommended
doreader read "scan.pdf" --out "scan-out" --ocr auto --lang id+en
# bila OCR belum terpasang (exit 5):
pip install -r requirements-ocr.txt            # sampaikan ke pengguna, jangan auto-install
# fallback visual:
doreader pages "scan.pdf" --pages 1-3 --dpi 150 --out "scan-out/pages"
```

## PDF terenkripsi

```bash
doreader text "rahasia.pdf" --pages 1-2 --password "…" --format json
```

Password salah atau tidak diberikan → exit 3 dengan pesan jelas. Jangan pernah menulis password
ke manifest, log, atau balasan.

## Layout ekstrem

```bash
doreader pages "poster.pdf" --pages 1 --dpi 150 --out "poster-out/pages"
```

Lalu baca PNG halaman secara visual dengan kemampuan vision.
