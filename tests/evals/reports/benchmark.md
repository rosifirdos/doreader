# Laporan Benchmark — E9

NFR-02 performance & NFR-07 token efficiency benchmark (outside OCR).

## Lingkungan

- Python 3.10.0 (Windows-10-10.0.26300-SP0)
- CPU count: 8

## Ringkasan

| Metrik | Hasil | Target | Status |
|---|---|---|---|
| `inspect` (median terburuk dari 5 fixture) | 0.883 dtk | < 1 dtk | PASS |
| Teks PDF 100 halaman (`big.pdf`, 100 hlm) | 0.932 dtk | < 10 dtk | PASS |
| `read` DOCX 1,064,772 byte | 1.603 dtk | < 3 dtk | PASS |
| Batch 50 file kecil (`--jobs 4`) | 3.911 dtk | <= 60 dtk | PASS |
| Token `inspect` (estimasi chars/4, median/maks) | 351 / 420 token | <= ~400 token (toleransi 10%) | PASS |
| `read` default PDF padat (130,139 karakter) | 40,000 karakter dikembalikan + penanda (truncated=True) | <= 40.000 karakter | PASS |

Semua target lulus: **YA**

## Detail `inspect`

| Fixture | Median (dtk) | Min (dtk) | Max (dtk) | stdout chars | Estimasi token |
|---|---|---|---|---|---|
| single.pdf | 0.732 | 0.722 | 0.737 | 1321 | 330 |
| sample.pdf | 0.732 | 0.700 | 0.759 | 1363 | 340 |
| tables.pdf | 0.738 | 0.716 | 0.762 | 1407 | 351 |
| rich.docx | 0.883 | 0.876 | 0.885 | 1580 | 395 |
| rich.pdf | 0.746 | 0.744 | 0.754 | 1683 | 420 |

## Detail workload

- Teks PDF 100 halaman: 11774 karakter dari 100 halaman, median 0.932 dtk.
- DOCX ~1 MB: ukuran 1,064,772 byte, `content.md` 758,110 karakter, median 1.603 dtk.
- Batch 50 file: 50 sukses, 0 gagal, median 3.911 dtk dengan `--jobs 4`.
- `read` default atas PDF padat (90 halaman, 130,139 karakter): mengembalikan 40,000 karakter dengan penanda terpotong; `content.md` di disk menyimpan 130,139 karakter penuh.
- Estimasi token memakai heuristik `panjang_karakter / 4` atas stdout JSON `inspect`.

Di luar cakupan benchmark: OCR (target terpisah ± 2–6 dtk/halaman CPU).
