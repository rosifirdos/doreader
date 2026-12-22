# Resep DOCX (E6 aktif)

> Status: **E6 (DOCX gambar & media)** – `inspect`, `read`, `text`, `tables`, `metadata`,
> `outline`, dan `images` untuk `.docx` sudah aktif, termasuk `read --images` dan
> `images --ocr-images`. `pages`/`ocr` khusus PDF.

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
  `<!-- page break -->`, text box, dan `[Gambar: alt]` (menjadi
  `![alt](images/image-NNN.ext)` bila `--images`);
- objek tertanam ditandai `[Objek tertanam: OLE]`, `[Diagram: alt]`, atau
  `[SmartArt: alt]` tanpa diekstrak/dieksekusi;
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

## Gambar & media (E6)

```bash
doreader images "laporan.docx" --out "laporan-out" --format json
doreader read "laporan.docx" --images --out "laporan-out" --format json
doreader images "laporan.docx" --ocr-images --lang id+en --out "laporan-out" --format json
```

- File gambar unik ditulis ke `DIR/images/image-NNN.<ext>` (format asli dipertahankan) +
  `DIR/images/images.json`; nama selalu deterministik dan aman (nama internal paket tidak
  pernah dipakai).
- **Dedupe SHA-256:** gambar identik hanya ditulis sekali; duplikat menunjuk `file`/`path`
  yang sama dengan entri di `occurrences[]` berisi anchor dan alt masing-masing.
- **Anchor & alt:** `anchor: {section, paragraph, cell_path}` (`paragraph` = indeks paragraf
  body 1-based; `cell_path` berisi `{table, row, col}` untuk gambar di sel tabel). `alt`
  berasal dari `descr`/`title`/`name` gambar atau fallback VML.
- **`read --images`:** `content.md` memuat `![alt](images/image-NNN.ext)` di posisi
  kemunculan. Gambar di dalam sel tabel ditandai setelah blok tabel (anchor sel tetap di
  manifest). Tanpa `--images`, `content.md` tetap memakai `[Gambar: alt]` dan folder
  `images/` tidak dibuat.
- **Objek tertanam:** OLE, chart, dan SmartArt hanya dicatat di `embedded_objects[]` dan
  ditandai di teks; tidak ada file objek yang diekstrak atau dieksekusi. Gambar EMF/WMF tetap
  diekstrak + warning (tidak didukung untuk pratinjau/OCR).
- **`--ocr-images`:** OCR gambar DOCX via backend E4 (EMF/WMF dilewati). Hasil masuk ke
  `text`/`ocr` per gambar, `occurrences[].text`, dan `data.ocr`. Tanpa backend: sukses
  (exit 0) + warning + `pip install -r requirements-ocr.txt`.
- **Tanpa gambar:** sukses, `count: 0`, `images_json: null`, folder `images/` tidak dibuat.
  `--pages` pada DOCX → exit 2; DOCX rusak/`.doc` → exit 3.

## Format lama `.doc` dan dokumen rusak

- `.doc` (OLE legacy) tidak didukung → exit 3, `hint` menyarankan simpan ulang sebagai
  `.docx` di Word/LibreOffice.
- DOCX rusak/terpotong → exit 3 (`corrupt-zip`), minta salinan utuh.
- Office terenkripsi → exit 3, sarankan simpan ulang tanpa enkripsi.
- File OOXML yang bukan Word (mis. `.xlsx`/`.pptx` yang diganti nama) → exit 3.

Semua error memakai envelope JSON terstruktur dengan `error.message`, `error.hint`,
`error.next`, dan exit code 3; tidak ada traceback di stdout.
