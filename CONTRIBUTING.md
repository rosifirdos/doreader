# Panduan Kontribusi

Terima kasih telah membantu mengembangkan `doreader`. Panduan singkat ini menjelaskan cara
menyiapkan lingkungan, menjalankan pemeriksaan, dan merilis versi baru.

## Lingkungan pengembangan

```bash
# 1. Pasang paket dalam mode editable + dependensi pengembangan
pip install -e ".[dev]"

# 2. OCR opsional (untuk test/penggunaan scan)
pip install -r requirements-ocr.txt
```

Persyaratan: Python ≥ 3.10. Inti hanya bergantung pada PyMuPDF, pdfplumber, python-docx, dan
Pillow; dependensi OCR dipisahkan di `requirements-ocr.txt`.

## Struktur singkat

- `doreader/` — folder Agent Skill yang siap disalin: `SKILL.md`, `scripts/` (CLI + `install.py`),
  `references/`, `assets/`. Jangan menaruh path lokal atau referensi file pengembangan internal
  di folder ini.
- `tests/` — unit, integration, schema, security, golden, fixtures sintetis, docs examples, dan
  evaluasi agent (`tests/evals/`).
- `PRD.md` — spesifikasi produk (dokumen lokal, tidak dipublikasikan).

## Pemeriksaan wajib

```bash
ruff check .
pytest
```

- **Fixture** dibuat sintetis oleh `tests/fixtures/generate_fixtures.py`; jangan menambahkan
  data pribadi. Regenerasi manual:
  `python tests/fixtures/generate_fixtures.py tests/fixtures/samples`.
- **Test dokumentasi** (`tests/integration/test_docs_examples.py`) mengekstrak blok perintah
  `bash` di `README.md` dan `doreader/SKILL.md`, lalu menjalankannya terhadap fixture sintetis.
  Saat menambah/mengubah contoh perintah, gunakan nama file contoh yang sudah dipetakan di test
  atau perbarui pemetaannya.
- **Coverage** (opsional lokal):
  `coverage run -m pytest && coverage combine && coverage report`.
- **Eval & benchmark** tersimpan di `tests/evals/reports/`; regenerasi dengan
  `python tests/evals/runner.py` dan `python tests/evals/benchmark.py`.

## Gaya kode

- Python bertipe (type hints), utf-8, lint `ruff` (konfigurasi di `pyproject.toml`).
- Pertahankan kontrak output: envelope JSON ber-`schema_version`, exit code baku, stdout hanya
  data, log ke stderr, error terstruktur dengan `hint`/`next`.
- Perbarui `SKILL.md`/`references/` bila perilaku CLI berubah, dan tambahkan test yang merujuk
  ID kebutuhan (FR) terkait.

## Rilis

1. Perbarui versi di `pyproject.toml`, `doreader/scripts/doreader/__init__.py`, dan
   `doreader/SKILL.md` (`metadata.version`).
2. Tambahkan entri baru di `CHANGELOG.md` (format Keep a Changelog).
3. Jalankan `ruff check .` dan `pytest`.
4. Buat arsip zip folder `doreader/` tanpa cache/`__pycache__`/`*.egg-info`, lalu verifikasi
   salinan hasil ekstraksi dengan `doctor` dan validator frontmatter `install.py --check`.
5. Commit, beri tag `vX.Y.Z`, dan publikasikan rilis beserta arsip zip.
