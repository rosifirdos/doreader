#!/usr/bin/env python3
"""Install the ``doreader`` Agent Skill into agent skill directories.

Examples
--------
Install for OpenCode (global)::

    python doreader/scripts/install.py --agent opencode

Install for every supported agent at project level::

    python doreader/scripts/install.py --agent all --scope project

Install into a custom skills directory (the skill is placed in ``DIR/doreader``)::

    python doreader/scripts/install.py --target /path/to/skills

Check which installations are detected and valid::

    python doreader/scripts/install.py --check

The script is dependency-free (Python >= 3.10), never downloads anything, and only
writes inside the selected skills directories. It validates ``SKILL.md`` against the
Agent Skills frontmatter rules before copying and after installing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

SKILL_NAME = "doreader"
SOURCE_DIR = Path(__file__).resolve().parent.parent

# Directories scanned by the supported agents (relative to home or to the project root).
AGENT_LOCATIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "opencode": {
        "global": (".config", "opencode", "skills"),
        "project": (".opencode", "skills"),
    },
    "claude": {
        "global": (".claude", "skills"),
        "project": (".claude", "skills"),
    },
    "agents": {
        "global": (".agents", "skills"),
        "project": (".agents", "skills"),
    },
}
AGENT_NAMES = tuple(AGENT_LOCATIONS)
IGNORE_PATTERNS = (
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "*.egg-info",
    ".pytest_cache",
    ".ruff_cache",
    ".DS_Store",
    "Thumbs.db",
)
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}


class InstallError(Exception):
    """User-facing installation error with a suggested fix."""

    def __init__(self, message: str, hint: str = "", exit_code: int = 1) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.exit_code = exit_code


def parse_frontmatter(text: str) -> tuple[dict[str, str], dict[str, str], str]:
    """Parse the small YAML subset used by SKILL.md frontmatter.

    Supports scalar top-level keys (optionally quoted) and one-level nested maps such
    as ``metadata:`` with string values. Returns ``(top, nested, body)``.
    """

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md harus diawali baris '---' (frontmatter YAML).")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration as exc:
        raise ValueError("Frontmatter SKILL.md tidak ditutup dengan baris '---'.") from exc

    top: dict[str, str] = {}
    nested: dict[str, str] = {}
    nested_name: str | None = None
    for offset, raw in enumerate(lines[1:end], start=2):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if "\t" in raw:
            raise ValueError(f"Baris {offset}: tab tidak diizinkan di frontmatter YAML.")
        if raw.startswith((" ", "-")):
            if not raw.startswith("  ") or not raw.strip():
                raise ValueError(f"Baris {offset}: indentasi frontmatter tidak valid.")
            if nested_name != "metadata":
                raise ValueError(f"Baris {offset}: nested key hanya didukung di 'metadata'.")
            key, sep, value = raw.strip().partition(":")
            if not sep or not key.strip():
                raise ValueError(f"Baris {offset}: entri metadata harus 'key: value'.")
            nested[key.strip()] = _unquote(value.strip())
            continue
        key, sep, value = raw.partition(":")
        if not sep or not key.strip():
            raise ValueError(f"Baris {offset}: baris frontmatter harus 'key: value'.")
        key = key.strip()
        value = value.strip()
        if key in top:
            raise ValueError(f"Baris {offset}: key frontmatter duplikat: {key}.")
        if value == "":
            nested_name = key
            top[key] = ""
            continue
        nested_name = None
        top[key] = _unquote(value)
    body = "\n".join(lines[end + 1 :])
    return top, nested, body


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        if value[0] == '"':
            return inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner.replace("''", "'")
    return value


def validate_frontmatter(text: str, *, folder_name: str) -> list[str]:
    """Validate ``SKILL.md`` against the Agent Skills frontmatter specification.

    Returns a list of human-readable problems (empty when valid).
    """

    errors: list[str] = []
    try:
        top, nested, body = parse_frontmatter(text)
    except ValueError as exc:
        return [str(exc)]

    unknown = sorted(set(top) - ALLOWED_FRONTMATTER_KEYS)
    if unknown:
        errors.append(f"Key frontmatter tidak dikenal: {', '.join(unknown)}.")

    name = top.get("name", "")
    if not name:
        errors.append("Field 'name' wajib diisi.")
    else:
        if not 1 <= len(name) <= 64:
            errors.append("Field 'name' harus 1-64 karakter.")
        if not NAME_RE.match(name):
            errors.append(
                "Field 'name' hanya boleh huruf kecil a-z, angka 0-9, dan tanda hubung "
                "tunggal (tidak di awal/akhir, tanpa '--')."
            )
        if name != folder_name:
            errors.append(
                f"Field 'name' ({name!r}) harus sama dengan nama folder skill ({folder_name!r})."
            )

    description = top.get("description", "")
    if not description:
        errors.append("Field 'description' wajib diisi dan tidak boleh kosong.")
    else:
        if len(description) > 1024:
            errors.append(
                f"Field 'description' {len(description)} karakter; maksimal 1024 karakter."
            )
        if description != description.strip():
            errors.append("Field 'description' tidak boleh diawali/diakhiri spasi.")

    compatibility = top.get("compatibility", "")
    if compatibility and len(compatibility) > 500:
        errors.append(
            f"Field 'compatibility' {len(compatibility)} karakter; maksimal 500 karakter."
        )

    if "metadata" in top:
        if top["metadata"] != "":
            errors.append("Field 'metadata' harus berupa mapping 'key: value' bertingkat.")
        elif not nested:
            errors.append("Field 'metadata' kosong; isi minimal satu pasangan key: value.")
        for key, value in nested.items():
            if not key or not isinstance(value, str):
                errors.append(f"Metadata '{key}' harus berupa string.")

    if not body.strip():
        errors.append("Body Markdown setelah frontmatter tidak boleh kosong.")
    return errors


def validate_skill_dir(skill_dir: Path) -> list[str]:
    """Validate an installed or source skill directory. Returns problems."""

    if not skill_dir.is_dir():
        return [f"Folder skill tidak ditemukan: {skill_dir}"]
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"SKILL.md tidak ditemukan di {skill_dir}"]
    try:
        text = skill_md.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"SKILL.md tidak dapat dibaca sebagai UTF-8: {exc}"]
    return validate_frontmatter(text, folder_name=skill_dir.name)


def agent_skills_root(agent: str, scope: str, *, project_dir: Path | None = None) -> Path:
    """Return the skills directory scanned by ``agent`` for ``scope``."""

    if agent not in AGENT_LOCATIONS:
        raise InstallError(
            f"Agent tidak dikenal: {agent!r}. Pilihan: {', '.join(AGENT_NAMES)}, all.",
            hint="Gunakan --agent opencode|claude|agents|all atau --target DIR.",
            exit_code=2,
        )
    parts = AGENT_LOCATIONS[agent][scope]
    base = Path.home() if scope == "global" else (project_dir or Path.cwd()).resolve()
    return base.joinpath(*parts)


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _ignore(_directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        for pattern in IGNORE_PATTERNS:
            if pattern.startswith("*"):
                if name.endswith(pattern[1:]):
                    ignored.add(name)
                    break
            elif name == pattern:
                ignored.add(name)
                break
    return ignored


def _remove_target(target: Path) -> None:
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)


def install_skill(
    source_dir: Path,
    skills_root: Path,
    *,
    mode: str = "copy",
    force: bool = False,
    dry_run: bool = False,
) -> Path:
    """Install the skill folder into ``skills_root/doreader`` and return its path."""

    target = skills_root / source_dir.name
    source_errors = validate_skill_dir(source_dir)
    if source_errors:
        raise InstallError(
            "Folder skill sumber tidak valid: " + " ".join(source_errors),
            hint="Perbaiki SKILL.md sebelum memasang skill.",
        )
    if target.exists() or target.is_symlink():
        if _is_within(source_dir, target) and target.resolve() == source_dir.resolve():
            raise InstallError(
                f"Target sama dengan folder sumber: {target}",
                hint="Pilih direktori skills lain dengan --target atau --agent.",
                exit_code=2,
            )
        if not force:
            raise InstallError(
                f"Instalasi sudah ada di {target}.",
                hint="Gunakan --force untuk menimpa, atau --check untuk memverifikasi.",
                exit_code=2,
            )
    if _is_within(source_dir, skills_root) and source_dir.resolve() != skills_root.resolve():
        # Copying into a directory inside the skill source would recursively copy itself.
        if target.resolve() != source_dir.resolve() and _is_within(target, source_dir):
            raise InstallError(
                f"Target berada di dalam folder skill sumber: {target}",
                hint="Pilih direktori skills lain dengan --target.",
                exit_code=2,
            )
    if dry_run:
        return target

    skills_root.mkdir(parents=True, exist_ok=True)
    if mode == "link":
        if target.exists() or target.is_symlink():
            _remove_target(target)
        try:
            os.symlink(source_dir, target, target_is_directory=True)
        except OSError as exc:
            raise InstallError(
                f"Gagal membuat tautan simbolik di {target}: {exc}",
                hint=(
                    "Di Windows, aktifkan Developer Mode atau jalankan sebagai admin, "
                    "atau gunakan --mode copy."
                ),
            ) from exc
        return target

    if mode != "copy":
        raise InstallError(
            f"Mode tidak dikenal: {mode!r}.", hint="Gunakan --mode copy atau --mode link.",
            exit_code=2,
        )

    temp_root = Path(tempfile.mkdtemp(prefix=".doreader-install-", dir=skills_root))
    try:
        staged = temp_root / source_dir.name
        shutil.copytree(source_dir, staged, ignore=_ignore)
        if target.exists() or target.is_symlink():
            _remove_target(target)
        try:
            staged.replace(target)
        except OSError:
            # Cross-device or Windows directory replace fallback.
            shutil.copytree(staged, target, ignore=_ignore)
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
    return target


def _normalize_agents(raw: str) -> list[str]:
    names: list[str] = []
    for part in raw.split(","):
        name = part.strip().lower()
        if not name:
            continue
        if name == "all":
            for agent in AGENT_NAMES:
                if agent not in names:
                    names.append(agent)
        elif name in AGENT_LOCATIONS:
            if name not in names:
                names.append(name)
        else:
            raise InstallError(
                f"Agent tidak dikenal: {name!r}. Pilihan: {', '.join(AGENT_NAMES)}, all.",
                hint="Contoh: --agent opencode,claude atau --agent all.",
                exit_code=2,
            )
    if not names:
        raise InstallError(
            "Tidak ada agent yang dipilih.",
            hint="Gunakan --agent opencode|claude|agents|all atau --target DIR.",
            exit_code=2,
        )
    return names


def _verification_steps(skill_dir: Path) -> list[str]:
    return [
        f'python "{skill_dir / "scripts" / "doreader.py"}" doctor --format json',
        "Muat ulang / buka sesi baru agent agar metadata skill terbaca.",
        'Uji tanpa menyebut nama skill, mis.: "Tolong ringkas laporan.pdf ini."',
    ]


def _print_report(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print(f"doreader install — {payload['action']}")
    print(f"  sumber: {payload['source']}")
    for item in payload["installations"]:
        state = "OK" if item["ok"] else "GAGAL"
        mode = f" ({item.get('mode')})" if item.get("mode") else ""
        print(f"  [{state}] {item['skill_dir']}{mode}")
        if item.get("agent"):
            print(f"         agent: {item['agent']} / {item.get('scope', '-')}")
        for problem in item.get("errors", []):
            print(f"         - {problem}")
        if "files" in item:
            print(f"         berkas: {item['files']} file, {item['bytes']} byte")
    if payload.get("hint"):
        print(f"  petunjuk: {payload['hint']}")
    steps = payload.get("next") or []
    if steps:
        print("  langkah berikutnya:")
        for step in steps:
            print(f"    - {step}")


def _install_one(
    agent: str,
    scope: str,
    skills_root: Path,
    source_dir: Path,
    *,
    mode: str,
    force: bool,
    dry_run: bool,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "agent": agent,
        "scope": scope,
        "skills_root": str(skills_root),
        "skill_dir": str(skills_root / source_dir.name),
        "mode": mode,
        "ok": False,
        "errors": [],
    }
    try:
        installed = install_skill(
            source_dir, skills_root, mode=mode, force=force, dry_run=dry_run
        )
        item["skill_dir"] = str(installed)
        if dry_run:
            item["ok"] = True
            item["dry_run"] = True
            return item
        errors = validate_skill_dir(installed)
        item["errors"] = errors
        if errors:
            return item
        item["ok"] = True
        if mode == "copy":
            files = [p for p in installed.rglob("*") if p.is_file()]
            item["files"] = len(files)
            item["bytes"] = sum(p.stat().st_size for p in files)
    except InstallError as exc:
        item["errors"] = [exc.message]
        if exc.hint:
            item["hint"] = exc.hint
    except OSError as exc:
        item["errors"] = [f"Operasi file gagal: {exc}"]
    return item


def _check_installations(
    agents: Iterable[str],
    scopes: Iterable[str],
    *,
    project_dir: Path | None,
    targets: Iterable[Path],
) -> list[dict[str, Any]]:
    seen: set[Path] = set()
    results: list[dict[str, Any]] = []
    candidates: list[tuple[str, str, Path]] = []
    for agent in agents:
        for scope in scopes:
            root = agent_skills_root(agent, scope, project_dir=project_dir)
            candidates.append((agent, scope, root))
    for target in targets:
        candidates.append(("custom", "target", target))

    for agent, scope, skills_root in candidates:
        skill_dir = skills_root / SKILL_NAME
        resolved = skill_dir.resolve() if skill_dir.exists() else skill_dir
        if resolved in seen:
            continue
        seen.add(resolved)
        exists = skill_dir.exists() or skill_dir.is_symlink()
        errors = validate_skill_dir(skill_dir) if exists else ["Belum terpasang."]
        results.append(
            {
                "agent": agent,
                "scope": scope,
                "skill_dir": str(skill_dir),
                "exists": exists,
                "is_symlink": skill_dir.is_symlink(),
                "ok": exists and not errors,
                "errors": errors,
            }
        )
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description=(
            "Pasang Agent Skill doreader ke direktori skills agent yang dipindai "
            "(OpenCode, Claude Code, ~/.agents, atau target kustom)."
        ),
    )
    parser.add_argument(
        "--agent",
        default=None,
        metavar="LIST",
        help=(
            "Agent tujuan: opencode, claude, agents, all, atau daftar dipisah koma "
            "(default: opencode; --check default: all)."
        ),
    )
    parser.add_argument(
        "--scope",
        choices=("global", "project"),
        default="global",
        help="Lingkup instalasi: global (~/) atau project (direktori kerja). Default: global.",
    )
    parser.add_argument(
        "--target",
        action="append",
        type=Path,
        default=[],
        metavar="DIR",
        help="Direktori skills kustom; skill dipasang di DIR/doreader (boleh berulang).",
    )
    parser.add_argument(
        "--mode",
        choices=("copy", "link"),
        default="copy",
        help="Metode instalasi: salin folder (copy, default) atau symlink (link).",
    )
    parser.add_argument("--force", action="store_true", help="Timpa instalasi yang sudah ada.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Tampilkan rencana instalasi tanpa menulis ke disk.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Periksa instalasi yang terdeteksi dan validitas SKILL.md.",
    )
    parser.add_argument("--json", action="store_true", help="Keluaran JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    project_dir = Path.cwd()
    raw_agent = args.agent if args.agent is not None else ("all" if args.check else "opencode")
    try:
        agents = _normalize_agents(raw_agent)
    except InstallError as exc:
        payload = {
            "ok": False,
            "action": "check" if args.check else "install",
            "source": str(SOURCE_DIR),
            "installations": [],
            "errors": [exc.message],
            "hint": exc.hint,
            "next": ["python scripts/install.py --help"],
        }
        _print_report(payload, args.json)
        return exc.exit_code
    scopes = (args.scope,) if not args.check else ("global", "project")

    if args.check:
        installations = _check_installations(
            agents, scopes, project_dir=project_dir, targets=args.target
        )
        any_ok = any(item["ok"] for item in installations)
        payload: dict[str, Any] = {
            "ok": any_ok,
            "action": "check",
            "source": str(SOURCE_DIR),
            "installations": installations,
            "next": [
                "Jika belum terpasang: python scripts/install.py --agent opencode",
                "Setelah terpasang: muat ulang sesi dan uji tanpa menyebut nama skill.",
                "Bila skill tetap tidak terpicu: lihat references/troubleshooting.md.",
            ],
        }
        _print_report(payload, args.json)
        return 0 if any_ok else 1

    source_errors = validate_skill_dir(SOURCE_DIR)
    if source_errors:
        payload = {
            "ok": False,
            "action": "install",
            "source": str(SOURCE_DIR),
            "installations": [],
            "errors": source_errors,
            "next": ["Perbaiki SKILL.md lalu jalankan ulang install.py."],
        }
        _print_report(payload, args.json)
        return 1

    installations: list[dict[str, Any]] = []
    for target in args.target:
        installations.append(
            _install_one(
                "custom",
                "target",
                target,
                SOURCE_DIR,
                mode=args.mode,
                force=args.force,
                dry_run=args.dry_run,
            )
        )
    if not args.target:
        for agent in agents:
            root = agent_skills_root(agent, args.scope, project_dir=project_dir)
            installations.append(
                _install_one(
                    agent,
                    args.scope,
                    root,
                    SOURCE_DIR,
                    mode=args.mode,
                    force=args.force,
                    dry_run=args.dry_run,
                )
            )

    ok = bool(installations) and all(item["ok"] for item in installations)
    hint = next((item.get("hint") for item in installations if item.get("hint")), "")
    steps: list[str] = []
    if ok and not args.dry_run:
        first = Path(installations[0]["skill_dir"])
        steps = _verification_steps(first)
        if any(item["scope"] == "project" for item in installations):
            steps.append(
                "Opsional (L3): salin assets/agents-snippet.md ke AGENTS.md/CLAUDE.md proyek."
            )
    elif ok and args.dry_run:
        steps = ["Jalankan ulang tanpa --dry-run untuk memasang."]
    else:
        steps = ["Perbaiki error di atas lalu jalankan ulang; gunakan --force untuk menimpa."]
    payload = {
        "ok": ok,
        "action": "install",
        "source": str(SOURCE_DIR),
        "installations": installations,
        "next": steps,
    }
    if hint:
        payload["hint"] = hint
    _print_report(payload, args.json)
    return 0 if ok else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
