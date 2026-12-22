"""Documentation examples executed as tests (E10, FR-66/FR-67/FR-73).

Every concrete command in the `bash` code blocks of ``README.md`` and
``doreader/SKILL.md`` is extracted and run against the synthetic fixtures. The
only adaptations are test-environment plumbing:

* example filenames are mapped to synthetic fixtures with the same role;
* ``PASSWORD_ANDA`` is replaced with the fixture's documented password;
* output directories are created inside a temporary working directory;
* ``install.py`` uses a temporary HOME;
* OCR is disabled via ``DOREADER_OCR_BACKEND=none`` so runs are fast and
  deterministic. Explicit ``ocr`` commands may then exit 5, exactly as the
  documentation describes for a missing optional backend; all other commands
  must exit 0.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import generate_fixtures
import pytest
from conftest import ROOT, SKILL_DIR

CLI_SCRIPT = SKILL_DIR / "scripts" / "doreader.py"
INSTALL_SCRIPT = SKILL_DIR / "scripts" / "install.py"

SHELL_BLOCK_RE = re.compile(r"```(?:bash|sh|shell)\n(.*?)```", re.S)
TEMPLATE_MARKERS = ("<skill-dir>", "<command>", "[opsi]", "<file>")

# Example filename in the docs -> synthetic fixture with the same role.
FIXTURE_MAP = {
    "laporan.pdf": "tables.pdf",  # 3 halaman, 3 tabel (output contoh README)
    "kontrak.pdf": "long.pdf",  # 20 halaman (contoh --pages 10-20)
    "gambar.pdf": "images.pdf",
    "scan.pdf": "scan.pdf",
    "rahasia.pdf": "encrypted.pdf",
    "proposal.docx": "rich.docx",
}
PASSWORD_PLACEHOLDERS = {"PASSWORD_ANDA", "…"}


@dataclass
class DocsEnv:
    workdir: Path
    home: Path
    invoices: Path
    samples: Path

    @property
    def env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["DOREADER_OCR_BACKEND"] = "none"
        env["HOME"] = str(self.home)
        env["USERPROFILE"] = str(self.home)
        env.pop("PYTHONPATH", None)
        env.pop("DOREADER_LOG", None)
        return env


def _extract_commands(doc_path: Path) -> list[list[str]]:
    """Return executable command token lists from the document's bash blocks."""

    text = doc_path.read_text(encoding="utf-8")
    commands: list[list[str]] = []
    for block in SHELL_BLOCK_RE.findall(text):
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if any(marker in line for marker in TEMPLATE_MARKERS):
                # Prasyarat berisi template sintaks, bukan perintah konkret.
                continue
            tokens = shlex.split(line, comments=True, posix=True)
            if tokens:
                commands.append(tokens)
    return commands


def _setup_docs_env(tmp_path: Path, samples: Path) -> DocsEnv:
    workdir = tmp_path / "work"
    home = tmp_path / "home"
    invoices = workdir / "invoices"
    workdir.mkdir()
    home.mkdir()
    invoices.mkdir()
    shutil.copy2(samples / "tables.pdf", invoices / "invoice-01.pdf")
    shutil.copy2(samples / "rich.docx", invoices / "invoice-02.docx")
    return DocsEnv(workdir=workdir, home=home, invoices=invoices, samples=samples)


def _map_token(token: str, docs_env: DocsEnv) -> str:
    if token in FIXTURE_MAP:
        return str(docs_env.samples / FIXTURE_MAP[token])
    if token == "./invoices":
        return str(docs_env.invoices)
    if token in PASSWORD_PLACEHOLDERS:
        return generate_fixtures.FIXTURE_PASSWORD
    return token


def _build_command(tokens: list[str], docs_env: DocsEnv) -> tuple[list[str], str | None]:
    """Translate a documented command line into argv for this environment."""

    head, *rest = tokens
    if head == "pip":
        assert rest and rest[0] == "install", f"Perintah pip tidak dikenal: {tokens}"
        # Verifikasi requirements tanpa akses jaringan: semua paket harus sudah terpasang.
        argv = [sys.executable, "-m", "pip", "install", "--dry-run", "--no-index", "--no-deps"]
        index = 1
        while index < len(rest):
            token = rest[index]
            if token == "-r" and index + 1 < len(rest):
                requirement = Path(rest[index + 1])
                if not requirement.is_absolute():
                    requirement = ROOT / requirement
                argv.extend(["-r", str(requirement)])
                index += 2
                continue
            argv.append(token)
            index += 1
        return argv, None

    if head == "python":
        assert rest, f"Perintah python tanpa skrip: {tokens}"
        script = Path(rest[0])
        if not script.is_absolute():
            script = ROOT / script
        assert script.is_file(), f"Skrip contoh tidak ditemukan: {script}"
        args = [_map_token(token, docs_env) for token in rest[1:]]
        if script.name == "install.py":
            return [sys.executable, str(script), *args], None
        return [sys.executable, str(script), *args], (args[0] if args else None)

    if head == "doreader":
        args = [_map_token(token, docs_env) for token in rest]
        return [sys.executable, str(CLI_SCRIPT), *args], (args[0] if args else None)

    raise AssertionError(f"Perintah contoh tidak dikenali: {tokens}")


def _uses_json_format(tokens: list[str]) -> bool:
    return any(
        tokens[index] == "--format" and tokens[index + 1] == "json"
        for index in range(len(tokens) - 1)
    )


@pytest.mark.parametrize(
    "doc_path, min_commands",
    [
        (ROOT / "README.md", 20),
        (SKILL_DIR / "SKILL.md", 15),
    ],
    ids=["readme", "skill_md"],
)
def test_fr66_fr73_doc_commands_run_as_documented(
    doc_path: Path,
    min_commands: int,
    tmp_path: Path,
    samples: Path,
    validate_envelope,
):
    commands = _extract_commands(doc_path)
    assert len(commands) >= min_commands, (
        f"Terlalu sedikit contoh perintah dieksekusi dari {doc_path}"
    )

    docs_env = _setup_docs_env(tmp_path, samples)
    for index, tokens in enumerate(commands, start=1):
        argv, subcommand = _build_command(tokens, docs_env)

        proc = subprocess.run(
            argv,
            cwd=str(docs_env.workdir),
            env=docs_env.env,
            capture_output=True,
            timeout=180,
            check=False,
        )
        stdout = proc.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        stderr = proc.stderr.decode("utf-8", errors="replace").replace("\r\n", "\n")
        label = f"{doc_path.name} contoh #{index}: {' '.join(tokens)}"

        assert "Traceback" not in stderr, f"{label}\nstderr:\n{stderr}"
        if subcommand == "ocr":
            # Dokumentasi: tanpa backend OCR -> exit 5 dengan hint instalasi; bila backend ada -> 0.
            assert proc.returncode in (0, 5), f"{label}\nexit={proc.returncode}\n{stdout}\n{stderr}"
        else:
            assert proc.returncode == 0, (
                f"{label}\nexit={proc.returncode}\nstdout:\n{stdout[:1500]}\nstderr:\n{stderr[:1500]}"
            )

        if subcommand is None:
            continue  # pip dry-run / skrip instalasi (keluaran teks biasa)

        assert stdout.strip(), f"{label}: stdout kosong"
        if _uses_json_format(tokens):
            envelope = json.loads(stdout)
            validate_envelope(envelope)
            assert envelope["schema_version"] == "1.0", label
            assert envelope["command"] == subcommand, label
            if proc.returncode == 0:
                assert envelope["status"] == "ok", label
            elif subcommand == "ocr":
                assert envelope["status"] == "error", label
                assert envelope["error"]["code"] == 5, label
                assert "requirements-ocr.txt" in envelope["error"]["hint"], label
            else:
                raise AssertionError(f"{label}: status tak terduga {envelope['status']}")


def test_fr66_doc_command_sources_cover_cheatsheet_commands():
    """Bagian penting cheatsheet harus benar-benar terekstrak untuk dijalankan."""

    readme_commands = _extract_commands(ROOT / "README.md")
    skill_commands = _extract_commands(SKILL_DIR / "SKILL.md")
    readme_text = [" ".join(tokens) for tokens in readme_commands]

    for command in (
        "doctor",
        "inspect",
        "read",
        "text",
        "tables",
        "metadata",
        "outline",
        "images",
        "pages",
        "ocr",
        "batch",
    ):
        assert any(f" {command} " in f" {line} " for line in readme_text), (
            f"Perintah {command} tidak dijalankan dari README"
        )

    assert any("pip install -r requirements.txt" in line for line in readme_text)
    assert any("install.py --agent opencode" in line for line in readme_text)
    assert len(skill_commands) >= 15
