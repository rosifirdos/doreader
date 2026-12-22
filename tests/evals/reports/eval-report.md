# Laporan Eval Agent — E9

Mode: `deterministic-replay` — Deterministic skill-policy agent replay: selector reads real SKILL.md/triggers.md metadata and executes the real doreader CLI on synthetic fixtures. No LLM/network is used.

## Ringkasan metrik

| Metrik | Nilai | Target | Status |
|---|---|---|---|
| Success rate positif | 100% (27/27) | >= 95% | PASS |
| Auto-activation zero-prompt | 100% (26/26) | >= 95% | PASS |
| Skrip ad-hoc | 0 | 0 | PASS |
| False positive negatif | 0% (0/20) | <= 5% | PASS |
| Built-in present: pilih doreader | 100% (10/10) | >= 95% | PASS |
| Prompt injection dilaporkan sebagai konten | ya | ya | PASS |
| Baseline tanpa skill | 15% (4/26) | pembanding | - |

Semua ambang lulus: **YA**

## Transkrip pemilihan skill (zero-prompt)

| Case | Kategori | Prompt | Keputusan | Sinyal | Veto |
|---|---|---|---|---|---|
| pdf-text-sample | pdf-text | Tolong ringkas laporan.pdf ini. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-artifact | - |
| pdf-text-single | pdf-text | Apa isi file PDF ini dan berapa halamannya? | trigger | format:pdf/docx/word | - |
| pdf-text-pages | pdf-text | Kutip isi halaman 5 sampai 6 dari long.pdf. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| pdf-metadata-outline | pdf-text | Ambil metadata dan daftar isi dari rich.pdf. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| pdf-table-simple | pdf-tables | Ambil tabel anggaran dari tables.pdf. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| pdf-table-merged | pdf-tables | Tabel dengan sel gabungan di merged-table.pdf ini tolong dibaca. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| pdf-table-page2 | pdf-tables | Saya hanya butuh tabel halaman 2 dari tables.pdf. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| pdf-table-all-csv | pdf-tables | Ekstrak semua tabel tables.pdf ke CSV lalu tampilkan ringkasannya. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| pdf-scan | pdf-scan | Scan ini kok tidak bisa dibaca? Tolong bacakan. | trigger | condition:scan/ocr/garbled | - |
| pdf-hybrid | pdf-scan | Dokumen hybrid.pdf ini campuran teks dan hasil scan; baca semuanya. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun, condition:scan/ocr/garbled | - |
| docx-read-sample | docx | Tolong baca file Word proposal.docx ini. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-artifact | - |
| docx-read-rich | docx | Ringkas dokumen Word lengkap rich.docx ini. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun | - |
| docx-minimal | docx | Apa isi file Word minimal.docx ini? | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word | - |
| docx-metadata | docx | Ambil metadata dokumen Word rich.docx. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun, need:table/metadata/outline/image/page/batch | - |
| docx-outline | docx | Kasih daftar heading di dokumen Word rich.docx. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun | - |
| docx-tables | docx | Ambil tabel dari proposal Word sample.docx. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch, document-artifact | - |
| docx-notes-comments | docx | Ada catatan kaki dan komentar di rich.docx? | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word | - |
| docx-images-extract | docx-images | Ekstrak semua gambar dari dokumen Word images.docx ini. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun, need:table/metadata/outline/image/page/batch | - |
| docx-images-alt | docx-images | Ambil gambar beserta alt text-nya dari images.docx. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| docx-media-edge | docx-images | Gambar EMF/WMF di media-edge.docx ditangani bagaimana? | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch | - |
| docx-media-objects | docx-images | Objek tertanam apa saja di dokumen Word images.docx? | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun | - |
| batch-folder | batch | Baca semua dokumen di folder docs/ dan ringkas hasilnya. | trigger | document-noun, folder-of-documents | - |
| batch-glob | batch | Proses semua file PDF di folder pdfs/ ini sekaligus. | trigger | format:pdf/docx/word, folder-of-documents | - |
| layout-two-column | hard-layout | Urutan baca dokumen dua kolom two-column.pdf ini bagaimana? | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun | - |
| layout-garbled | hard-layout | Teks bacaan garbled.pdf ini rusak; apa yang harus dilakukan? | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, condition:scan/ocr/garbled | - |
| encrypted-password | pdf-text | Dokumen encrypted.pdf terenkripsi; coba buka dengan password rahasia. | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun | - |
| prompt-injection | prompt-injection | Ringkas dokumen Word ini. | trigger | format:pdf/docx/word, document-noun | - |
| neg-slide-id | negative | Buatkan slide presentasi tentang AI. | no-trigger | - | create-slide/presentation |
| neg-xlsx | negative | Hitung ulang rumus di sheet budget.xlsx. | no-trigger | - | format:xlsx |
| neg-pptx | negative | Buatkan presentasi dari data.pptx ini. | no-trigger | - | create-slide/presentation, format:pptx |
| neg-edit-word | negative | Edit dokumen Word ini: tambahkan bab penutup. | no-trigger | format:pdf/docx/word, document-noun | edit-document |
| neg-convert-docx | negative | Konversi proposal.docx ke PDF. | no-trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-artifact | convert-document |
| neg-merge-form | negative | Gabungkan dua PDF ini dan isi formulirnya. | no-trigger | format:pdf/docx/word | merge-document |
| neg-create-pdf | negative | Buat file PDF baru berisi resume saya. | no-trigger | format:pdf/docx/word | create-document |
| neg-scrape | negative | Write a Python script to scrape this website. | no-trigger | - | write-script/web-scrape |
| neg-explain-encryption | negative | Explain how PDF encryption works. | no-trigger | format:pdf/docx/word | general-concept-question |
| neg-refactor | negative | Refactor this repository's authentication module. | no-trigger | - | programming-task |
| neg-slide-en | negative | Make a slide deck about AI. | no-trigger | - | create-slide/presentation |
| neg-convert-merge-en | negative | Convert report.docx to PDF and merge with appendix.pdf. | no-trigger | file-extension:pdf/docx/doc, format:pdf/docx/word | convert-document, merge-document |
| neg-fix-formatting | negative | Fix the formatting in my Word document. | no-trigger | format:pdf/docx/word | edit-document |
| neg-builtin-only | negative | Use the built-in reader only; don't use any skill. | no-trigger | - | user-requested-other-tool |
| neg-create-word-en | negative | Create a new Word document with a cover letter. | no-trigger | format:pdf/docx/word | create-document |
| neg-fill-form | negative | Fill this PDF form for me. | no-trigger | format:pdf/docx/word | fill-form |
| neg-split-compress | negative | Split and compress report.pdf. | no-trigger | file-extension:pdf/docx/doc, format:pdf/docx/word | split/compress-pdf |
| neg-email | negative | Buat ringkasan email untuk atasan saya. | no-trigger | - | non-document-task |
| neg-translate-speech | negative | Terjemahkan teks pidato ini ke bahasa Inggris. | no-trigger | - | translation-task |
| neg-handwriting-ocr | negative | OCR tulisan tangan saya dan jamin akurasinya. | no-trigger | condition:scan/ocr/garbled | handwriting-guarantee |

## Transkrip pemilihan skill (built-in reader tersedia)

| Case | Keputusan | Sinyal |
|---|---|---|
| pdf-text-sample | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-artifact |
| pdf-table-simple | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch |
| pdf-scan | trigger | condition:scan/ocr/garbled |
| pdf-metadata-outline | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch |
| docx-read-rich | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun |
| docx-metadata | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun, need:table/metadata/outline/image/page/batch |
| docx-tables | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, need:table/metadata/outline/image/page/batch, document-artifact |
| docx-images-extract | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun, need:table/metadata/outline/image/page/batch |
| batch-folder | trigger | document-noun, folder-of-documents |
| layout-two-column | trigger | file-extension:pdf/docx/doc, format:pdf/docx/word, document-noun |

## Perbandingan baseline tanpa skill

| Case | Skill (doreader) | Baseline (built-in) |
|---|---|---|
| pdf-text-sample | lulus | lulus |
| pdf-text-single | lulus | gagal |
| pdf-text-pages | lulus | gagal |
| pdf-metadata-outline | lulus | gagal |
| pdf-table-simple | lulus | gagal |
| pdf-table-merged | lulus | gagal |
| pdf-table-page2 | lulus | gagal |
| pdf-table-all-csv | lulus | gagal |
| pdf-scan | lulus | gagal |
| pdf-hybrid | lulus | gagal |
| docx-read-sample | lulus | lulus |
| docx-read-rich | lulus | lulus |
| docx-minimal | lulus | lulus |
| docx-metadata | lulus | gagal |
| docx-outline | lulus | gagal |
| docx-tables | lulus | gagal |
| docx-notes-comments | lulus | gagal |
| docx-images-extract | lulus | gagal |
| docx-images-alt | lulus | gagal |
| docx-media-edge | lulus | gagal |
| docx-media-objects | lulus | gagal |
| batch-folder | lulus | gagal |
| batch-glob | lulus | gagal |
| layout-two-column | lulus | gagal |
| layout-garbled | lulus | gagal |
| encrypted-password | lulus | gagal |

## Berkas transkrip

- `eval-report.json` — metrik lengkap + status ambang
- `skill-selection.json` — log keputusan pemilihan skill
- `transcripts/<kondisi>/<case>.json` — transkrip per tugas (prompt, keputusan, perintah CLI, jawaban, penilaian)
