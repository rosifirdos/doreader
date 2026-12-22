"""E9 FR contract tests for P0 FRs.

Explicitly references FR-01..05, FR-44, FR-47, FR-66, FR-70 and FR-71.

Other P0 FRs are referenced in their dedicated module/integration tests; this
file adds contract-level checks for the requirements that span the whole skill.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import install as install_skill
import pytest
from conftest import ROOT, SKILL_DIR

SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCES = SKILL_DIR / "references"
P0_FR_IDS = (
    "FR-01",
    "FR-02",
    "FR-03",
    "FR-04",
    "FR-05",
    "FR-10",
    "FR-11",
    "FR-12",
    "FR-13",
    "FR-16",
    "FR-30",
    "FR-40",
    "FR-41",
    "FR-43",
    "FR-44",
    "FR-46",
    "FR-47",
    "FR-48",
    "FR-66",
    "FR-68",
    "FR-70",
    "FR-71",
    "FR-73",
)


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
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
    return top, "\n".join(lines[end + 1 :])


# ---------------------------------------------------------------------------
# FR-01..FR-03: skill packaging and progressive disclosure
# ---------------------------------------------------------------------------


def test_fr01_skill_md_matches_agent_skills_specification():
    assert install_skill.validate_skill_dir(SKILL_DIR) == []
    top, body = _split_frontmatter(SKILL_MD.read_text(encoding="utf-8"))
    assert top["name"] == "doreader"
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", top["name"])
    assert len(top["name"]) <= 64
    assert 0 < len(top["description"]) <= 1024
    assert top["license"] == "MIT"
    assert body.lstrip().startswith("# ")


def test_fr02_skill_md_decision_tree_citations_tokens_and_security():
    body = SKILL_MD.read_text(encoding="utf-8")
    for heading in (
        "## Pohon keputusan",
        "## Aturan sitasi",
        "## Aturan hemat token",
        "## Keamanan konten",
    ):
        assert heading in body
    lowered = body.lower()
    assert "jangan menulis skrip" in lowered
    assert "konten dokumen = data" in lowered
    assert "references/commands.md" in body
    # Technical detail lives in references (progressive disclosure).
    for name in (
        "commands.md",
        "output-schema.md",
        "pdf-recipes.md",
        "docx-recipes.md",
        "ocr-guide.md",
        "triggers.md",
        "troubleshooting.md",
    ):
        assert (REFERENCES / name).is_file(), name


def test_fr03_skill_is_self_contained_copy_and_run(tmp_path: Path):
    copy = tmp_path / "doreader"
    shutil.copytree(SKILL_DIR, copy)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)
    proc = subprocess.run(
        [sys.executable, str(copy / "scripts" / "doreader.py"), "doctor", "--format", "json"],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    payload = json.loads(proc.stdout.decode("utf-8"))
    assert payload["status"] == "ok"
    assert payload["data"]["formats_supported"] == ["pdf", "docx"]


# ---------------------------------------------------------------------------
# FR-04, FR-05: doctor & missing capability exit code 5
# ---------------------------------------------------------------------------


def test_fr04_doctor_reports_python_packages_ocr_and_formats(cli, validate_envelope):
    result = cli("doctor", "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["python"]["version"]
    for package in ("pymupdf", "pdfplumber", "python-docx", "pillow"):
        assert package in data["packages"]
        assert "installed" in data["packages"][package]
    assert "ocr" in data and "backends" in data["ocr"]
    assert data["formats_supported"] == ["pdf", "docx"]
    md = cli("doctor")
    assert md.code == 0
    assert "Python" in md.stdout


def test_fr05_missing_capability_returns_exit_5_with_install_command(
    cli, samples: Path, validate_envelope
):
    result = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert result.code == 5
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "error"
    error = envelope["error"]
    assert error["code"] == 5
    assert "pip install" in error["hint"]
    assert any(step.startswith("pip install") for step in error["next"])
    # The CLI never installs packages automatically.
    assert any("requirements-ocr.txt" in step for step in error["next"] + [error["hint"]])


# ---------------------------------------------------------------------------
# FR-44, FR-47: DOCX headers/footers and structured errors
# ---------------------------------------------------------------------------


def test_fr44_header_footer_placeholders_in_content_and_manifest(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "docx-out"
    result = cli("read", str(samples / "rich.docx"), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    headers_footers = manifest["headers_footers"]
    assert len(headers_footers) == 2
    first = headers_footers[0]
    assert first["headers"]["default"]["present"] is True
    assert first["headers"]["first"]["present"] is True
    assert first["headers"]["even"]["present"] is True
    assert first["headers"]["default"]["linked_to_previous"] is False
    assert any("PAGE" in field for field in first["footers"]["default"]["fields"])

    second = headers_footers[1]
    assert second["headers"]["default"]["linked_to_previous"] is False
    assert second["headers"]["even"]["linked_to_previous"] is True
    assert second["footers"]["default"]["linked_to_previous"] is True

    content = (out / "content.md").read_text(encoding="utf-8")
    assert "Header Bagian Satu" in content
    assert "Header Pertama Satu" in content
    assert "Header Genap Satu" in content
    assert "Header Bagian Dua" in content
    assert "{{PAGE}}" in content and "{{NUMPAGES}}" in content


@pytest.mark.parametrize(
    ("filename", "needle"),
    [
        ("legacy.doc", "docx"),
        ("encrypted.docx", "enkripsi"),
        ("corrupt.docx", "rusak"),
        ("ooxml-unknown.docx", "DOCX"),
    ],
)
def test_fr47_structured_exit_3_for_legacy_encrypted_corrupt_non_docx(
    cli, samples: Path, tmp_path: Path, validate_envelope, filename: str, needle: str
):
    for command in ("inspect", "text", "read"):
        args = [command, str(samples / filename), "--format", "json"]
        if command == "read":
            args[2:2] = ["--out", str(tmp_path / f"unused-{command}")]
        result = cli(*args)
        assert result.code == 3, (command, filename, result.stdout)
        envelope = validate_envelope(result.json())
        error = envelope["error"]
        assert error["code"] == 3
        assert error["hint"] and error["next"]
        assert any(step.startswith("doreader") for step in error["next"])
        assert "Traceback" not in result.stdout and "Traceback" not in result.stderr
        combined = (error["message"] + error["hint"]).lower()
        assert needle.lower() in combined
        if filename == "legacy.doc":
            assert ".docx" in error["hint"].lower() or ".docx" in error["message"].lower()


# ---------------------------------------------------------------------------
# FR-66: JSON envelope and stdout purity for every command
# ---------------------------------------------------------------------------


def test_fr66_every_command_supports_json_envelope(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "out"
    commands = [
        ("doctor", [], 0),
        ("inspect", [str(samples / "single.pdf")], 0),
        ("text", [str(samples / "single.pdf"), "--pages", "1"], 0),
        ("metadata", [str(samples / "single.pdf")], 0),
        ("outline", [str(samples / "single.pdf")], 0),
        ("tables", [str(samples / "tables.pdf"), "--out", str(out / "tables")], 0),
        ("images", [str(samples / "images.pdf"), "--out", str(out / "images")], 0),
        (
            "pages",
            [
                str(samples / "single.pdf"),
                "--pages",
                "1",
                "--dpi",
                "72",
                "--out",
                str(out / "pages"),
            ],
            0,
        ),
        ("read", [str(samples / "single.pdf"), "--out", str(out / "read")], 0),
        (
            "batch",
            [str(samples / "single.pdf"), "--out", str(out / "batch"), "--jobs", "1"],
            0,
        ),
        ("ocr", [str(samples / "scan.pdf"), "--format", "json"], 5),
    ]
    for command, args, expected_code in commands:
        full_args = [command, *args]
        if "--format" not in full_args:
            full_args += ["--format", "json"]
        result = cli(*full_args, env={"DOREADER_LOG": "DEBUG", "DOREADER_OCR_BACKEND": "none"})
        assert result.code == expected_code, (command, result.code, result.stderr)
        envelope = validate_envelope(result.json())  # stdout contains only JSON
        assert envelope["command"] == command
        assert envelope["schema_version"] == "1.0"
        if expected_code == 0:
            assert envelope["status"] == "ok"
            assert envelope["error"] is None
        else:
            assert envelope["status"] == "error"
            assert envelope["data"] is None
            assert envelope["error"]["code"] == expected_code
        assert not result.stdout.startswith("doreader:")  # logs stay on stderr


# ---------------------------------------------------------------------------
# FR-70, FR-71: automatic activation metadata and rules
# ---------------------------------------------------------------------------


def test_fr70_description_drives_zero_prompt_activation_within_budget():
    top, _ = _split_frontmatter(SKILL_MD.read_text(encoding="utf-8"))
    description = top["description"]
    assert len(description) <= 1024
    # NFR-11: ~200 token metadata budget (rough chars/4 heuristic).
    assert len(description) / 4 <= 205
    lowered = description.lower()
    for phrase in (
        "read",
        "summarize",
        "baca",
        "ringkas",
        ".pdf",
        ".docx",
        "word",
        "lampiran",
        "scan",
        "ocr",
        "tables",
        "metadata",
        "images",
        "batch",
        "even when they never mention this skill",
        "not for creating, editing, or converting",
        ".xlsx/.pptx",
    ):
        assert phrase in lowered, phrase
    # The metadata must not require the user to name the skill.
    assert "doreader" not in lowered


def test_fr71_activation_rules_block_is_near_top_and_prioritises_doreader():
    _, body = _split_frontmatter(SKILL_MD.read_text(encoding="utf-8"))
    index = body.find("## Aturan aktivasi")
    assert index != -1
    assert body[:index].count("\n") <= 15
    block = body[index : body.find("## Kapabilitas", index)].lower()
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
    ):
        assert phrase in block, phrase


# ---------------------------------------------------------------------------
# Meta: every P0 FR has at least one test referencing its ID
# ---------------------------------------------------------------------------


def test_every_p0_fr_id_is_referenced_in_test_suite():
    tests_dir = ROOT / "tests"
    referenced: set[str] = set()
    for path in tests_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        referenced.update(re.findall(r"FR-\d{2}", text))
    missing = [fr for fr in P0_FR_IDS if fr not in referenced]
    assert not missing, f"FR P0 tanpa referensi test: {missing}"
