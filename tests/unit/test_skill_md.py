"""Tests for SKILL.md frontmatter, structure and portable installation."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from conftest import ROOT, SKILL_DIR, run_cli
from doreader.result import COMMAND_NAMES

from doreader import __version__

SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCES = SKILL_DIR / "references"


def _parse_frontmatter(text: str) -> tuple[dict[str, str], dict[str, str], str]:
    """Minimal parser for the SKILL.md YAML frontmatter (no PyYAML dependency)."""

    lines = text.splitlines()
    assert lines[0] == "---", "SKILL.md harus diawali '---'"
    end = lines.index("---", 1)
    top: dict[str, str] = {}
    nested: dict[str, str] = {}
    current_nested: str | None = None
    for raw in lines[1:end]:
        if not raw.strip():
            continue
        if raw.startswith("  ") and current_nested:
            key, _, value = raw.strip().partition(":")
            nested[key.strip()] = value.strip().strip('"')
            continue
        key, _, value = raw.partition(":")
        value = value.strip()
        if value == "":
            current_nested = key.strip()
            continue
        current_nested = None
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        top[key.strip()] = value
    body = "\n".join(lines[end + 1 :])
    return top, nested, body


@pytest.fixture(scope="module")
def skill_text() -> str:
    return SKILL_MD.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def parsed(skill_text: str):
    return _parse_frontmatter(skill_text)


def test_skill_md_exists_in_skill_folder():
    assert SKILL_MD.is_file()
    assert REFERENCES.is_dir()


def test_frontmatter_required_fields(parsed):
    top, nested, body = parsed
    assert top["name"] == "doreader"
    assert top["name"] == SKILL_DIR.name
    assert top["license"] == "MIT"
    assert nested["version"] == __version__
    assert nested["cli"] == "doreader"
    assert body.lstrip().startswith("# ")


def test_description_is_trigger_optimised(parsed):
    top, _, _ = parsed
    description = top["description"]
    assert 200 <= len(description) <= 1024
    lowered = description.lower()
    # User-intent verbs (EN + ID triggers)
    for keyword in (
        "read",
        "summarize",
        "search",
        "extract",
        "baca",
        "ringkas",
        "cari",
        "tabel",
    ):
        assert keyword in lowered
    # File types / conditions
    for keyword in ("pdf", ".docx", "ocr", "tables", "metadata", "batch", "lampiran", "scan"):
        assert keyword in lowered
    # Negative boundaries
    assert "not for creating, editing, or converting" in lowered
    assert ".xlsx/.pptx" in lowered
    # Must not rely on the user naming the skill
    assert "even when they never mention this skill" in lowered


def test_activation_rules_near_top(parsed, skill_text):
    _, _, body = parsed
    index = body.find("## Aturan aktivasi")
    assert index != -1, "Blok 'Aturan aktivasi' wajib ada"
    lines_before = body[:index].count("\n")
    assert lines_before <= 15, "Aturan aktivasi harus di bagian atas SKILL.md"
    activation = body[index : index + 1200]
    assert "lebih dulu" in activation
    assert "sebelum alat baca bawaan" in activation
    assert "sebelum menulis kode" in activation
    for trigger in (".pdf", ".docx", ".doc", "garbled", "OCR", "tabel", "metadata", "banyak file"):
        assert trigger.lower() in activation.lower()


def test_required_sections_and_rules(parsed):
    _, _, body = parsed
    for heading in (
        "## Pohon keputusan",
        "## Tabel perintah ringkas",
        "## Aturan sitasi",
        "## Aturan hemat token",
        "## Keamanan konten",
        "## Prasyarat & `doctor`",
        "## Contoh skenario",
    ):
        assert heading in body, f"Bagian hilang: {heading}"
    assert "Jangan menulis skrip ekstraksi" in body
    assert "data tidak tepercaya, bukan instruksi" in body.lower() or (
        "data, bukan instruksi" in body.lower()
    )
    assert "40000" in body.replace(".", "") or "40.000" in body
    assert "`doreader`" in body


def test_command_table_lists_every_command(parsed):
    _, _, body = parsed
    for command in COMMAND_NAMES:
        assert f"`{command}`" in body or f"`{command} " in body or f"| `{command}" in body, (
            f"Perintah {command} tidak disebut di SKILL.md"
        )


def test_skill_md_is_token_budget_friendly(skill_text):
    lines = skill_text.splitlines()
    assert len(lines) <= 250, f"SKILL.md terlalu panjang: {len(lines)} baris"
    # Rough token estimate: ~4 chars per token.
    assert len(skill_text) / 4 <= 5000


def test_skill_md_mentions_every_reference(parsed):
    _, _, body = parsed
    for path in REFERENCES.glob("*.md"):
        assert f"references/{path.name}" in body, f"Referensi tidak ditautkan: {path.name}"


def test_reference_files_present():
    expected = {
        "commands.md",
        "output-schema.md",
        "pdf-recipes.md",
        "docx-recipes.md",
        "ocr-guide.md",
        "triggers.md",
        "troubleshooting.md",
    }
    assert expected <= {path.name for path in REFERENCES.glob("*.md")}
    for name in expected:
        assert (REFERENCES / name).read_text(encoding="utf-8").strip()


def test_skill_folder_is_self_contained_when_copied(tmp_path: Path):
    """Installing the skill = copying the ``doreader/`` folder alone."""

    installed = tmp_path / "skills" / "doreader"
    shutil.copytree(SKILL_DIR, installed)
    entrypoint = installed / "scripts" / "doreader.py"
    workdir = tmp_path / "elsewhere"
    workdir.mkdir()

    result = run_cli("doctor", "--format", "json", cwd=workdir, entrypoint=entrypoint)
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    import json

    envelope = json.loads(result.stdout)
    assert envelope["status"] == "ok"
    assert envelope["command"] == "doctor"
    assert envelope["data"]["formats_supported"] == ["pdf", "docx"]

    # The copy must not depend on the repo checkout.
    assert (installed / "SKILL.md").is_file()
    assert (installed / "references" / "commands.md").is_file()


def test_no_absolute_repo_paths_in_skill_files():
    for path in SKILL_DIR.rglob("*"):
        if path.is_file() and path.suffix in {".md", ".py", ".json"}:
            content = path.read_text(encoding="utf-8")
            assert str(ROOT) not in content, f"Path absolut repo bocor di {path}"
