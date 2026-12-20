# Resep DOCX (target E5–E6)

> Kerangka referensi (E1). Resep di bawah adalah kontrak yang akan dipenuhi epic E5–E6.

## Melihat struktur

```bash
doreader inspect "proposal.docx" --format json
doreader outline "proposal.docx" --format json   # struktur heading
doreader metadata "proposal.docx" --format json
```

## Membaca isi lengkap

```bash
doreader read "proposal.docx" --out "proposal-out" --format json
```

`content.md` untuk DOCX memuat penanda `<!-- section: N -->`, `<!-- header: default -->`,
`<!-- footer: default -->`, rujukan tabel `[Tabel 1 → tables/table-001.csv]`, catatan kaki
`Footnote [^1]`, dan komentar `Komentar (Nama, tanggal): ...`.

## Tabel

```bash
doreader tables "proposal.docx" --format csv --out "proposal-out"
```

## Gambar

Gambar hanya diekstrak bila diminta:

```bash
doreader images "proposal.docx" --out "proposal-out"
doreader read "proposal.docx" --out "proposal-out" --images
doreader images "proposal.docx" --out "proposal-out" --ocr-images --lang id+en
```

## Format lama `.doc` dan dokumen rusak

- `.doc` (OLE legacy) tidak didukung → exit 3, sarankan simpan ulang sebagai `.docx` di Word/LibreOffice.
- DOCX rusak/terpotong → exit 3 (`corrupt-zip`), minta salinan utuh.
- Office terenkripsi → exit 3, sarankan simpan ulang tanpa enkripsi.
