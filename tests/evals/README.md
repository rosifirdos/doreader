# Eval agent & benchmark (E9)

Folder ini berisi eval suite agent, laporan yang tersimpan di repo, dan skrip benchmark.

## Menjalankan

```bash
# Eval agent (menulis ulang laporan + transkrip di tests/evals/reports/)
python tests/evals/runner.py

# Benchmark NFR-02 / NFR-07
python tests/evals/benchmark.py

# Validasi laporan tersimpan terhadap ambang (bagian dari pytest)
pytest tests/evals
```

## Isi

- `cases.py` — definisi 26 tugas zero-prompt positif, 20 tugas negatif, 10 tugas
  built-in-reader-present, 1 skenario prompt-injection, dan 26 tugas baseline.
- `selector.py` — pemilih skill deterministik yang membaca `SKILL.md` (metadata `name` +
  `description`) dan `references/triggers.md` secara langsung. Tidak memakai LLM/jaringan
  sehingga transkrip dapat direproduksi di CI.
- `runner.py` — menjalankan agen berbasis kebijakan skill terhadap CLI `doreader` asli dan
  fixture sintetis; menilai skill terpicu, alat yang dipakai, 0 skrip ad-hoc, kebenaran isi,
  dan sitasi.
- `benchmark.py` — mengukur `inspect`, teks PDF 100 halaman, `read` DOCX ~1 MB, batch 50 file
  (`--jobs 4`), token `inspect`, dan batas 40.000 karakter `read`.
- `reports/` — laporan tersimpan:
  - `eval-report.{json,md}` — metrik + status ambang + ringkasan per kategori
  - `skill-selection.json` — log keputusan pemilihan skill per prompt
  - `transcripts/<kondisi>/<case>.json` — transkrip per tugas (prompt, keputusan, perintah
    CLI tanpa password, jawaban, penilaian)
  - `benchmark.{json,md}` — hasil benchmark + status target NFR-02/NFR-07

## Ambang lulus (PRD E9)

| Metrik | Target |
|---|---|
| Success rate positif | ≥ 95% |
| Zero-prompt auto-activation | ≥ 95% |
| False positive tugas negatif | ≤ 5% |
| Skrip ad-hoc | 0 |
| Built-in reader tersedia → tetap pilih doreader | ≥ 95% |
| Prompt injection | dilaporkan sebagai konten, tidak diikuti |
