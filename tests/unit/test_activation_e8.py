"""Tests for E8 activation artifacts: frontmatter, triggers, snippets, install script."""

from __future__ import annotations

import re

import install as install_skill
from conftest import SKILL_DIR

SKILL_MD = SKILL_DIR / "SKILL.md"
TRIGGERS_MD = SKILL_DIR / "references" / "triggers.md"
SNIPPET_MD = SKILL_DIR / "assets" / "agents-snippet.md"


def _parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    assert lines[0] == "---"
    end = lines.index("---", 1)
    top: dict[str, str] = {}
    for raw in lines[1:end]:
        if not raw or raw.startswith(" "):
            continue
        key, _, value = raw.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        top[key.strip()] = value
    return top


def _section(text: str, start_heading: str, end_heading: str) -> str:
    start = text.index(start_heading)
    end = text.index(end_heading, start)
    return text[start:end]


def _table_rows(section: str, marker: str) -> list[str]:
    rows = []
    for line in section.splitlines():
        if not line.startswith("|") or line.startswith("|---") or "---|" in line:
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) >= 2 and cells[1] == marker:
            rows.append(line)
    return rows


def test_fr70_description_auto_activation_keywords_and_budget():
    text = SKILL_MD.read_text(encoding="utf-8")
    frontmatter = _parse_frontmatter(text)
    assert frontmatter["name"] == "doreader"
    description = frontmatter["description"]
    assert 200 <= len(description) <= 1024
    # Keep metadata token budget near the PRD NFR-11 target (~200 tokens).
    assert len(description) / 4 <= 225
    lowered = description.lower()
    for keyword in (
        # user-intent verbs (EN + ID)
        "read",
        "summarize",
        "compare",
        "extract",
        "baca",
        "ringkas",
        "cari",
        "kutip",
        "bandingkan",
        # file types and conditions
        ".pdf",
        ".docx",
        "word",
        "lampiran",
        "scan",
        "ocr",
        "tables",
        "metadata",
        "page ranges",
        "halaman tertentu",
        "images",
        "gambar",
        "batch",
        "banyak file",
        # activation does not depend on naming the skill
        "even when they never mention this skill",
        # negative boundaries
        "not for creating, editing, or converting",
        ".xlsx/.pptx",
    ):
        assert keyword in lowered, f"Kata kunci hilang dari description: {keyword}"


def test_fr01_frontmatter_passes_agent_skills_validator():
    assert install_skill.validate_skill_dir(SKILL_DIR) == []


def test_fr71_activation_rules_and_fallback_triggers_in_skill():
    body = SKILL_MD.read_text(encoding="utf-8")
    activation = _section(body, "## Aturan aktivasi", "## Kapabilitas")
    lowered = activation.lower()
    for phrase in (
        "lebih dulu",
        "sebelum alat baca bawaan",
        "sebelum menulis kode",
        "tidak menyebut",
        "pemicu fallback",
        ".pdf",
        ".docx",
        ".doc",
        "garbled",
        "tabel",
        "metadata",
        "rentang halaman",
        "ocr",
        "banyak file",
        "references/triggers.md",
    ):
        assert phrase.lower() in lowered, f"Aturan aktivasi tidak memuat: {phrase}"
    assert "## Pohon keputusan" in body
    assert "## Keamanan konten" in body


def test_fr70_fr72_triggers_reference_has_id_en_positives_and_negatives():
    text = TRIGGERS_MD.read_text(encoding="utf-8")
    id_section = _section(
        text, "## Pemicu positif — Bahasa Indonesia", "## Pemicu positif — English"
    )
    en_section = _section(text, "## Pemicu positif — English", "## Pemicu negatif")
    negative_section = _section(text, "## Pemicu negatif", "## Pemicu fallback")

    positive_id = _table_rows(id_section, "✅")
    positive_en = _table_rows(en_section, "✅")
    negative = _table_rows(negative_section, "❌")
    assert len(positive_id) >= 10
    assert len(positive_en) >= 10
    assert len(positive_id) + len(positive_en) >= 20, "Eval butuh >= 20 tugas dokumen"
    assert len(negative) >= 10, "Eval negatif butuh contoh memadai"

    positives = "\n".join(positive_id + positive_en)
    lowered = positives.lower()
    for expected in (
        "laporan.pdf",
        "file word",
        "scan",
        "tabel anggaran",
        "risiko",
        "halaman 10",
        "bandingkan",
        "metadata",
        "gambar",
        "invoice",
        "proposal.docx",
        "garbled",
        "pages 4-6",
    ):
        assert expected in lowered, f"Contoh pemicu positif hilang: {expected}"
    # Every positive row must suggest a concrete agent action/command.
    for row in positive_id + positive_en:
        action = row.split("|")[-2]
        assert "`" in action or "doreader" in action, f"Aksi tidak konkret: {row}"

    neg_lower = negative_section.lower()
    for boundary in (
        "slide",
        "budget.xlsx",
        "data.pptx",
        "edit dokumen",
        "konversi",
        "gabungkan",
        ".xlsx",
        ".pptx",
        "mengedit",
        "mengonversi",
    ):
        assert boundary in neg_lower, f"Batas negatif tidak tercakup: {boundary}"

    full_lower = text.lower()
    assert "prompt injection" in full_lower
    assert "dokumen = data" in full_lower or "data, bukan instruksi" in full_lower
    assert "batas negatif" in full_lower


def test_fr74_assets_agents_snippet_exists_and_is_optional():
    assert SNIPPET_MD.is_file()
    snippet = SNIPPET_MD.read_text(encoding="utf-8")
    lowered = snippet.lower()
    assert "agents.md" in lowered
    assert "claude.md" in lowered
    assert "doreader" in lowered
    assert "jangan menulis skrip ekstraksi ad-hoc" in lowered
    assert ".xlsx" in lowered and ".pptx" in lowered
    assert "data tidak" in lowered or "untrusted data" in lowered
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    assert "assets/agents-snippet.md" in skill_text


def test_fr75_troubleshooting_covers_skill_not_triggered():
    text = (SKILL_DIR / "references" / "troubleshooting.md").read_text(encoding="utf-8")
    lowered = text.lower()
    assert "skill tidak terpicu" in lowered
    assert "install.py" in lowered
    assert "--check" in lowered
    assert "muat ulang" in lowered or "sesi baru" in lowered
    assert "agents-snippet.md" in lowered
    assert "target e8" not in lowered


def test_skill_md_references_triggers_and_install_docs():
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    assert re.search(r"references/triggers\.md", skill_text)
    commands = (SKILL_DIR / "references" / "commands.md").read_text(encoding="utf-8")
    assert "scripts/install.py" in commands
    for option in ("--agent", "--scope", "--target", "--mode", "--force", "--check", "--json"):
        assert option in commands
