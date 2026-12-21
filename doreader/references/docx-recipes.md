# Resep DOCX (E5 aktif; gambar di E6)

> Status: **E5 (DOCX core)** — `inspect`, `read`, `text`, `tables`, `metadata`, dan `outline`
> untuk `.docx` sudah aktif. `images` DOCX masih exit 5 sampai E6; `pages`/`ocr` khusus PDF.

## Melihat struktur

```bash
doreader inspect "proposal.docx" --format json        # section, paragraf, tabel, gambar, header/footer, catatan, komentar, metadata
doreader outline "proposal.docx" --format json        # struktur heading (style + outlineLvl)
doreader metadata "proposal.docx" --format json       # core, app, dan custom properties
```

`inspect` DOCX memvalidasi paket OOXML dan mengembalikan `recommended: "read"`, hitungan
elemen, serta ringkasan metadata. Field PDF (`text_layer`, `pages_without_text`) tidak ada.

## Membaca isi lengkap

```bash
doreader read "proposal.docx" --out "proposal-out" --format json
```

`content.md` untuk DOCX memuat, berurutan sesuai posisi aslinya:

- `<!-- section: N -->` untuk setiap section;
- header/footer per section: `<!-- header: default|first|even -->` … `<!-- /header -->` dan
  `<!-- footer: default|first|even -->` … `<!-- /footer -->`. Field `PAGE`/`NUMPAGES`
  menjadi `{{PAGE}}`/`{{NUMPAGES}}`. Section yang linked-to-previous mewarisi isi section
  sebelumnya dan ditandai `linked_to_previous: true` di JSON/manifest;
- heading Markdown (`#`…`######`), daftar bullet/bernomor bertingkat, bold/italic
  (`**…**`, `*…*`, `***…***`), hyperlink `[teks](url)` / `[teks](#anchor)`,
  `<!-- page break -->`, text box, dan `[Gambar: alt]`;
- rujukan tabel `[Tabel 1 → tables/table-001.csv]` (dengan `--no-tables`, tabel Markdown
  ditulis inline);
- rujukan catatan kaki/akhir `Footnote [^1]` / `Endnote [^endnote-1]` di posisi kemunculan,
  definisinya di akhir `content.md`;
- komentar setelah paragraf jangkar: `Komentar (Budi, 2026-01-12): Perbaiki angka ini.`

Tracked changes default ditampilkan sebagai tampilan final (sisipan diterima, hapusan
diabaikan). Untuk melihat keduanya:

```bash
doreader text "proposal.docx" --tracked-changes all --format md
# … Kalimat {+tambahan+} normal {-dihapus-} final.
```

Data JSON `read` DOCX memuat `outputs`, `counts` (`sections`, `tables`, `images`,
`footnotes`, `endnotes`, `comments`, `headers`, `footers`), `tables`, `headers_footers`,
`comments`, `footnotes`, `endnotes`; `manifest.json` menyalin field-field tersebut.

## Tabel

```bash
doreader tables "proposal.docx" --format json --out "proposal-out"
doreader tables "proposal.docx" --format csv --out "proposal-out"
doreader tables "proposal.docx" --format md --out "proposal-out"
```

- Setiap tabel → `tables/table-NNN.csv` + `tables/tables.json`.
- Sel gabungan (`gridSpan`, `vMerge`) dicatat di `merged_cells` (0-based `row`, `col`,
  `rowspan`, `colspan`, `value`). Teks di sel kiri-atas; sel tercakup dikosongkan di CSV
  sehingga jumlah kolom logis tetap. Ada warning bila tabel memiliki sel gabungan.
- Baris header (`w:tblHeader`) ditandai `header_row: true` dan `header_rows: [...]`.
- Anchor posisi: `anchor: {section, paragraph, cell_path}`; `paragraph` = indeks paragraf
  body global 1-based.
- Tabel bersarang diekstrak sebagai entri terpisah (`nested: true`, `parent`, `cell:
  [row, col]`, `anchor.cell_path`); sel induk merujuk `[Tabel N]`. Representasi ini
  dijelaskan di field `notes` pada `tables.json`.
- DOCX tanpa tabel → sukses, `count: 0`, `tables: []`, `tables.json` tetap ditulis.

## Metadata

`metadata` DOCX mengembalikan:

- core props: `title`, `subject`, `creator`, `keywords`, `created`, `modified`,
  `last_modified_by`, `revision`, `category`, `description`, `content_status`,
  `last_printed` (juga di `core`);
- app props: `company`, `application`, `app_version`, statistik lain di `app`;
- custom props: `custom` (tipe string/integer/float/boolean/null dipertahankan).

Field yang tidak ada bernilai `null`; `custom` kosong `{}`.

## Gambar (E6)

Gambar DOCX belum diekstrak di E5: `text`/`content.md` hanya menampilkan penanda
`[Gambar: alt]` di posisi kemunculan; `images` DOCX masih exit 5, dan `read --images`
memberi warning penundaan E6 tanpa menggagalkan `read`.

## Format lama `.doc` dan dokumen rusak

- `.doc` (OLE legacy) tidak didukung → exit 3, `hint` menyarankan simpan ulang sebagai
  `.docx` di Word/LibreOffice.
- DOCX rusak/terpotong → exit 3 (`corrupt-zip`), minta salinan utuh.
- Office terenkripsi → exit 3, sarankan simpan ulang tanpa enkripsi.
- File OOXML yang bukan Word (mis. `.xlsx`/`.pptx` yang diganti nama) → exit 3.

Semua error memakai envelope JSON terstruktur dengan `error.message`, `error.hint`,
`error.next`, dan exit code 3; tidak ada traceback di stdout.
