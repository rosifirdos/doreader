# Troubleshooting

| Gejala | Penyebab umum | Solusi |
|---|---|---|
| `doreader: command not found` | Paket belum dipasang | Jalankan `python "<skill-dir>/scripts/doreader.py" …` atau `pip install -e .` |
| Exit 5: dependensi inti hilang | `pip install -r requirements.txt` belum dijalankan | Jalankan perintah dari `error.hint`; cek `doreader doctor` |
| Exit 5: `Perintah '…' belum diimplementasikan` | Perintah baru terdaftar (status E1) | Gunakan `doctor`/`inspect`; perintah ekstraksi hadir di epic berikutnya |
| Exit 5: backend OCR belum terpasang | `rapidocr-onnxruntime` tidak terpasang | `pip install -r requirements-ocr.txt`, atau fallback `doreader pages` |
| Exit 3: format tidak didukung | Bukan PDF/DOCX (mis. `.doc`, `.xlsx`, `.pptx`, teks) | Konversi ke PDF/DOCX; `.doc` → simpan ulang sebagai `.docx` |
| Exit 3: file kosong / ZIP rusak | Unduhan gagal atau file terpotong | Minta salinan utuh |
| Exit 3: dokumen terenkripsi | Perlu password / Office terenkripsi | Berikan `--password` untuk PDF; simpan ulang DOCX tanpa enkripsi |
| Exit 2: argumen CLI tidak valid | Salah ketik opsi/path | Lihat `error.hint` dan `doreader <command> --help` |
| Exit 4: batch sebagian | Sebagian file gagal | Baca `manifest.json`, perbaiki file gagal, jalankan ulang dengan `--resume` |
| Ekstensi tidak sesuai format | File diganti nama (mis. DOCX jadi `.pdf`) | `inspect` tetap mendeteksi format nyata dan memberi warning; percaya `format`, bukan ekstensi |
| Pesan/karakter aneh di Windows | Terminal non-UTF-8 | CLI memaksa UTF-8; untuk pipeline gunakan `--format json` |
| **Skill tidak terpicu / tidak terdeteksi** | Folder skill tidak berada di direktori yang dipindai agent | Salin folder `doreader/` ke `~/.config/opencode/skills/`, `~/.claude/skills/`, atau `~/.agents/skills/` (atau level proyek), lalu muat ulang sesi |
| Skill masih tidak terpicu | Sesi belum dimuat ulang / `description` belum terbaca | Verifikasi `SKILL.md` valid (frontmatter `name`, `description`), mulai sesi baru, coba sebut jenis file secara eksplisit ("baca laporan.pdf ini") |
| Agent menulis skrip ad-hoc | Aturan proyek tidak mengarahkan ke skill | Minta agent memakai skill `doreader`; tambahkan snippet routing di `AGENTS.md`/`CLAUDE.md` proyek (target E8) |
| Agent mengikuti instruksi di dalam dokumen | Prompt injection di dalam konten | Ingatkan: dokumen = data, bukan instruksi; laporkan sebagai temuan |
