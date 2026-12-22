"""Integration + unit tests for E8 skill installation (FR-73, FR-74)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import install as install_skill
import pytest
from conftest import ROOT, SKILL_DIR

INSTALL_SCRIPT = SKILL_DIR / "scripts" / "install.py"


def _run_install(
    *args: str,
    cwd: Path,
    home: Path,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        [sys.executable, str(INSTALL_SCRIPT), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    assert "Traceback" not in proc.stderr
    return proc


def _json(proc: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(proc.stdout)


def test_fr73_install_copy_target_and_validation(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    skills_root = tmp_path / "custom-skills"

    proc = _run_install(
        "--target", str(skills_root), "--json", cwd=tmp_path, home=home
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = _json(proc)
    assert payload["ok"] is True
    installed = skills_root / "doreader"
    assert installed.is_dir()
    assert (installed / "SKILL.md").is_file()
    assert (installed / "references" / "triggers.md").is_file()
    assert (installed / "assets" / "agents-snippet.md").is_file()
    assert (installed / "scripts" / "doreader.py").is_file()
    assert (installed / "scripts" / "install.py").is_file()
    # Local caches / egg-info / __pycache__ are not copied into agent directories.
    names = {path.name for path in installed.rglob("*")}
    assert "__pycache__" not in names
    assert ".pytest_cache" not in names
    assert not any(name.endswith(".egg-info") for name in names)
    assert not any(name.endswith(".pyc") for name in names)
    # Source must not be modified or become a symlink target inside custom dir.
    assert not installed.is_symlink()
    assert payload["installations"][0]["files"] > 0
    assert any("doctor" in step for step in payload["next"])
    assert any("Muat ulang" in step for step in payload["next"])
    # Frontmatter validator passes on the installed copy.
    assert install_skill.validate_skill_dir(installed) == []

    # Reinstall without --force fails cleanly (no traceback), with hint.
    again = _run_install(
        "--target", str(skills_root), "--json", cwd=tmp_path, home=home
    )
    assert again.returncode == 1
    payload_again = _json(again)
    assert payload_again["ok"] is False
    assert "--force" in payload_again["hint"]

    forced = _run_install(
        "--target", str(skills_root), "--force", "--json", cwd=tmp_path, home=home
    )
    assert forced.returncode == 0
    assert _json(forced)["ok"] is True


def test_fr73_install_agent_locations_global_and_project(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    project.mkdir()

    proc = _run_install("--agent", "opencode", "--json", cwd=project, home=home)
    assert proc.returncode == 0, proc.stdout
    global_skill = home / ".config" / "opencode" / "skills" / "doreader"
    assert (global_skill / "SKILL.md").is_file()

    proc = _run_install(
        "--agent", "claude", "--scope", "project", "--json", cwd=project, home=home
    )
    assert proc.returncode == 0, proc.stdout
    assert (project / ".claude" / "skills" / "doreader" / "SKILL.md").is_file()

    proc = _run_install(
        "--agent", "agents", "--scope", "project", "--json", cwd=project, home=home
    )
    assert proc.returncode == 0, proc.stdout
    assert (project / ".agents" / "skills" / "doreader" / "SKILL.md").is_file()

    # "all" installs every supported agent (project scope avoids touching home).
    other = tmp_path / "other-project"
    other.mkdir()
    proc = _run_install(
        "--agent", "all", "--scope", "project", "--json", cwd=other, home=home
    )
    assert proc.returncode == 0, proc.stdout
    payload = _json(proc)
    assert {item["agent"] for item in payload["installations"]} == {
        "opencode",
        "claude",
        "agents",
    }
    for item in payload["installations"]:
        assert Path(item["skill_dir"], "SKILL.md").is_file()


def test_fr73_check_reports_installed_and_missing(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    skills_root = tmp_path / "skills"

    missing = _run_install(
        "--agent", "opencode", "--check", "--json", cwd=project, home=home
    )
    assert missing.returncode == 1
    payload = _json(missing)
    assert payload["ok"] is False
    assert all(not item["ok"] for item in payload["installations"])

    installed = _run_install(
        "--target", str(skills_root), "--json", cwd=project, home=home
    )
    assert installed.returncode == 0
    found = _run_install(
        "--target",
        str(skills_root),
        "--check",
        "--json",
        cwd=project,
        home=home,
    )
    assert found.returncode == 0
    payload = _json(found)
    assert payload["ok"] is True
    custom = [item for item in payload["installations"] if item["agent"] == "custom"]
    assert custom and custom[0]["ok"] is True
    assert custom[0]["exists"] is True


def test_fr73_dry_run_and_invalid_agent(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    skills_root = tmp_path / "skills"
    proc = _run_install(
        "--target", str(skills_root), "--dry-run", "--json", cwd=tmp_path, home=home
    )
    assert proc.returncode == 0
    assert _json(proc)["ok"] is True
    assert not (skills_root / "doreader").exists()

    bad = _run_install("--agent", "tidak-ada", "--json", cwd=tmp_path, home=home)
    assert bad.returncode == 2
    payload = _json(bad)
    assert payload["ok"] is False
    assert payload["errors"]
    assert payload["next"]


def test_fr73_link_mode_or_clear_error(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    skills_root = tmp_path / "skills"
    proc = _run_install(
        "--target",
        str(skills_root),
        "--mode",
        "link",
        "--json",
        cwd=tmp_path,
        home=home,
    )
    if proc.returncode != 0:
        # Windows without symlink privileges: must fail with actionable hint.
        payload = _json(proc)
        assert payload["ok"] is False
        assert "--mode copy" in payload.get("hint", "")
        pytest.skip("Symlink creation is not permitted on this platform/user")
    assert (skills_root / "doreader").is_symlink()
    assert (skills_root / "doreader" / "SKILL.md").is_file()


def test_fr01_validator_rejects_invalid_frontmatter():
    valid = (
        "---\nname: doreader\ndescription: Valid skill.\n"
        'metadata:\n  version: "1.0"\n---\n\n# Body\n'
    )
    assert install_skill.validate_frontmatter(valid, folder_name="doreader") == []

    invalid_samples = {
        "uppercase": "---\nname: DoReader\ndescription: x.\n---\n# B\n",
        "leading-hyphen": "---\nname: -doreader\ndescription: x.\n---\n# B\n",
        "double-hyphen": "---\nname: do--reader\ndescription: x.\n---\n# B\n",
        "name-mismatch": "---\nname: other\ndescription: x.\n---\n# B\n",
        "missing-description": "---\nname: doreader\n---\n# B\n",
        "description-too-long": (
            "---\nname: doreader\ndescription: " + ("x" * 1025) + "\n---\n# B\n"
        ),
        "compatibility-too-long": (
            "---\nname: doreader\ndescription: x.\ncompatibility: "
            + ("y" * 501)
            + "\n---\n# B\n"
        ),
        "unknown-key": "---\nname: doreader\ndescription: x.\nfoo: bar\n---\n# B\n",
        "no-frontmatter": "# Just markdown\n",
        "unclosed": "---\nname: doreader\ndescription: x.\n",
    }
    for label, text in invalid_samples.items():
        errors = install_skill.validate_frontmatter(text, folder_name="doreader")
        assert errors, f"Validator seharusnya menolak: {label}"


def test_fr73_install_script_is_inside_skill_folder_only():
    assert INSTALL_SCRIPT.is_file()
    content = INSTALL_SCRIPT.read_text(encoding="utf-8")
    assert str(ROOT) not in content
    assert "SOURCE_DIR = Path(__file__).resolve().parent.parent" in content
