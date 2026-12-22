"""E10 documentation & v1.0 release contract tests (FR-01/FR-03/FR-66/FR-67/FR-73)."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import install as install_skill
from conftest import ROOT, SKILL_DIR, run_cli

from doreader import __version__

README = ROOT / "README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
LICENSE = ROOT / "LICENSE"
SKILL_MD = SKILL_DIR / "SKILL.md"

TEXT_SUFFIXES = {".md", ".py", ".json", ".txt"}


def _section(text: str, start: str, end: str) -> str:
    begin = text.index(start)
    finish = text.index(end, begin)
    return text[begin:finish]


def test_e10_version_is_1_0_0_everywhere():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject)
    assert match is not None
    assert match.group(1) == __version__ == "1.0.0"
    assert "Development Status :: 5 - Production/Stable" in pyproject

    skill_text = SKILL_MD.read_text(encoding="utf-8")
    metadata_version = re.search(r'(?m)^\s+version:\s*"([^"]+)"', skill_text)
    assert metadata_version is not None
    assert metadata_version.group(1) == "1.0.0"

    changelog = CHANGELOG.read_text(encoding="utf-8")
    assert re.search(r"(?m)^## \[1\.0\.0\] - \d{4}-\d{2}-\d{2}$", changelog)
    assert "1.0.0" in README.read_text(encoding="utf-8")


def test_e10_changelog_and_license_are_release_ready():
    changelog = CHANGELOG.read_text(encoding="utf-8")
    assert changelog.startswith("# Changelog")
    assert "Keep a Changelog" in changelog
    assert "Semantic Versioning" in changelog
    for heading in ("### Added", "### Changed", "### Security"):
        assert heading in changelog
    assert "[Unreleased]" in changelog
    assert re.search(r"\[1\.0\.0\]:", changelog)

    license_text = LICENSE.read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Permission is hereby granted, free of charge" in license_text


def test_fr73_readme_quickstart_installs_skill_and_reads_in_at_most_three_steps():
    readme = README.read_text(encoding="utf-8")
    quickstart = _section(readme, "## Quickstart", "## Contoh output")

    steps = re.findall(r"(?m)^\*\*(\d+)\.", quickstart)
    assert 1 <= len(steps) <= 3, f"Quickstart harus <= 3 langkah, ditemukan {len(steps)}"
    assert steps == [str(number) for number in range(1, len(steps) + 1)]

    ordered_commands = (
        "pip install -r requirements.txt",
        "install.py --agent opencode",
        "doreader.py doctor",
        "doreader.py read laporan.pdf --out laporan-out --tables",
    )
    positions = [quickstart.index(needle) for needle in ordered_commands]
    assert positions == sorted(positions), (
        "Urutan quickstart harus: dependensi -> pasang skill -> doctor -> read"
    )
    assert "install.py --agent opencode --check" in quickstart


def test_fr73_fr75_readme_and_contributing_cover_installation_and_development():
    readme = README.read_text(encoding="utf-8")
    for heading in (
        "## Masalah & solusi",
        "## Fitur",
        "## Kompatibilitas agent",
        "## Quickstart (3 langkah)",
        "## Contoh output",
        "## Lisensi",
    ):
        assert heading in readme, f"Bagian README hilang: {heading}"

    for expected in (
        "OpenCode",
        "Claude Code",
        "~/.config/opencode/skills/doreader/",
        "~/.claude/skills/doreader/",
        "~/.agents/skills/doreader/",
        ".opencode/skills/doreader/",
        ".claude/skills/doreader/",
        "AGENTS.md",
        "CLAUDE.md",
        "PRD.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "LICENSE",
        "doreader/SKILL.md",
        "doreader/references/",
    ):
        assert expected in readme, f"README tidak memuat: {expected}"

    contributing = CONTRIBUTING.read_text(encoding="utf-8")
    for expected in (
        "ruff check .",
        "pytest",
        "CHANGELOG.md",
        "tests/integration/test_docs_examples.py",
        "CHANGELOG",
        "tag",
    ):
        assert expected in contributing, f"CONTRIBUTING.md tidak memuat: {expected}"


def test_fr01_fr67_skill_folder_has_no_internal_development_references():
    forbidden = [
        (re.escape(str(ROOT)), "path absolut repo pengembangan"),
        (re.escape("tests/"), "rujukan folder test internal"),
        (re.escape("repo pengembangan"), "rujukan repo pengembangan"),
        (r"\bPRD\b", "rujukan dokumen PRD internal"),
        (r"\bepic\b", "label epic internal"),
        (r"\bE[1-9]\b", "label epic internal"),
        (re.escape("portofolio"), "path lokal pengembang"),
    ]
    for path in sorted(SKILL_DIR.rglob("*")):
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        if "__pycache__" in path.parts or any(part.endswith(".egg-info") for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8")
        for pattern, description in forbidden:
            assert not re.search(pattern, text, re.IGNORECASE), (
                f"{description} ({pattern!r}) ditemukan di {path.relative_to(ROOT)}"
            )


def test_fr01_skill_frontmatter_passes_release_validator():
    assert install_skill.validate_skill_dir(SKILL_DIR) == []


def test_fr03_fr73_release_zip_is_valid_and_copyable(tmp_path: Path, samples: Path):
    archive = tmp_path / f"doreader-{__version__}.zip"
    excluded_dirs = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}

    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(SKILL_DIR.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(SKILL_DIR)
            if any(part in excluded_dirs or part.endswith(".egg-info") for part in relative.parts):
                continue
            if path.suffix in {".pyc", ".pyo"}:
                continue
            bundle.write(path, (Path(SKILL_DIR.name) / relative).as_posix())

    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        assert names
        assert all(name.startswith("doreader/") for name in names)
        assert not any(
            "__pycache__" in name or name.endswith(".pyc") or ".egg-info" in name for name in names
        )
        bundle.extractall(tmp_path / "extracted")

    extracted = tmp_path / "extracted" / "doreader"
    assert install_skill.validate_skill_dir(extracted) == []

    workdir = tmp_path / "elsewhere"
    workdir.mkdir()
    entrypoint = extracted / "scripts" / "doreader.py"

    doctor = run_cli("doctor", "--format", "json", cwd=workdir, entrypoint=entrypoint)
    assert doctor.code == 0, doctor.stderr
    doctor_envelope = json.loads(doctor.stdout)
    assert doctor_envelope["status"] == "ok"
    assert doctor_envelope["data"]["core_ready"] is True

    read = run_cli(
        "read",
        str(samples / "tables.pdf"),
        "--out",
        str(workdir / "bundle"),
        "--tables",
        "--format",
        "json",
        cwd=workdir,
        entrypoint=entrypoint,
    )
    assert read.code == 0, read.stderr
    envelope = json.loads(read.stdout)
    assert envelope["status"] == "ok"
    assert envelope["data"]["counts"]["tables"] == 3
    assert (workdir / "bundle" / "content.md").is_file()
    assert (workdir / "bundle" / "manifest.json").is_file()
