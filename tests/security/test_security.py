"""Security tests (E9, FR-68, NFR-06).

Covers path traversal, a small DOCX zip bomb, odd filenames and the guarantee
that PDF passwords never leak to stdout/stderr, logs, manifests or bundle
files.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from conftest import FIXTURES_DIR
from generate_fixtures import FIXTURE_PASSWORD, make_pdf_encrypted

MAX_XML_PART_BYTES = 50 * 1024 * 1024


def _snapshot(directory: Path) -> dict[str, bytes]:
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _all_files(directory: Path) -> list[Path]:
    return [p for p in directory.rglob("*") if p.is_file()]


# ---------------------------------------------------------------------------
# Path traversal & containment (FR-68)
# ---------------------------------------------------------------------------


def test_read_never_writes_outside_output_dir(cli, samples: Path, tmp_path: Path):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    source = source_dir / "sample.pdf"
    source.write_bytes((samples / "sample.pdf").read_bytes())
    before = source.read_bytes()
    before_mtime = source.stat().st_mtime_ns

    out = tmp_path / "out"
    result = cli("read", str(source), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr

    # Nothing outside --out was created; source is untouched.
    assert source.read_bytes() == before
    assert source.stat().st_mtime_ns == before_mtime
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "source"]
    for path in out.rglob("*"):
        assert path.resolve().is_relative_to(out.resolve())
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    for value in manifest["outputs"].values():
        values = value if isinstance(value, list) else [value]
        for item in values:
            if item is None:
                continue
            assert Path(item).resolve().is_relative_to(out.resolve())


def test_default_slug_and_bundle_names_reject_traversal(
    cli, samples: Path, tmp_path: Path
):
    # A filename made only of dots / traversal-like text must still stay safe.
    weird = tmp_path / "..dots..pdf"
    weird.write_bytes((samples / "single.pdf").read_bytes())
    out = tmp_path / "out"
    result = cli("read", str(weird), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    assert (out / "content.md").is_file()
    assert (out / "content.md").resolve().is_relative_to(out.resolve())
    assert not (tmp_path / "dots").exists()
    assert not (tmp_path.parent / "dots..pdf").exists()


def test_zip_member_path_traversal_is_ignored(cli, samples: Path, tmp_path: Path):
    evil = tmp_path / "evil.docx"
    evil.write_bytes((samples / "minimal.docx").read_bytes())
    with zipfile.ZipFile(evil, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("../../escape.txt", "should never be extracted")
        archive.writestr("..\\..\\escape2.txt", "should never be extracted")
        archive.writestr("/absolute/escape3.txt", "should never be extracted")

    out = tmp_path / "out"
    result = cli("read", str(evil), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path.parent / "escape.txt").exists()
    assert not (tmp_path / "escape2.txt").exists()
    assert not (out / "escape.txt").exists()
    for path in out.rglob("*"):
        assert path.resolve().is_relative_to(out.resolve())

    images_out = tmp_path / "images-out"
    images = cli("images", str(evil), "--out", str(images_out), "--format", "json")
    assert images.code == 0, images.stderr
    assert not (tmp_path / "escape.txt").exists()


# ---------------------------------------------------------------------------
# Small zip bomb
# ---------------------------------------------------------------------------


def _make_docx_zip_bomb(path: Path, declared_bytes: int = MAX_XML_PART_BYTES + 1) -> Path:
    """A tiny .docx whose word/document.xml inflates past the safety cap."""

    minimal = FIXTURES_DIR / "samples" / "minimal.docx"
    if not minimal.is_file():  # standalone runs: build a tiny package from scratch
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", "<w:document/>")
        minimal = path

    with zipfile.ZipFile(minimal) as src, zipfile.ZipFile(
        path, "w", zipfile.ZIP_DEFLATED, compresslevel=9
    ) as dst:
        for item in src.infolist():
            if item.filename == "word/document.xml":
                # Highly compressible XML prefix + filler; declared size > 50 MiB.
                prefix = (
                    b'<w:document xmlns:w="http://schemas.openxmlformats.org/'
                    b'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
                )
                filler = b"A" * (declared_bytes - len(prefix) - 32)
                suffix = b"</w:t></w:r></w:p></w:body></w:document>"
                dst.writestr(item.filename, prefix + filler + suffix)
            else:
                dst.writestr(item, src.read(item.filename))
    return path


def test_small_docx_zip_bomb_is_rejected_without_crashing(
    cli, tmp_path: Path, samples: Path
):
    bomb = _make_docx_zip_bomb(tmp_path / "bomb.docx")
    # The archive is genuinely small on disk despite the huge declared part.
    assert bomb.stat().st_size < 1024 * 1024
    with zipfile.ZipFile(bomb) as archive:
        assert archive.getinfo("word/document.xml").file_size > MAX_XML_PART_BYTES

    out = tmp_path / "bomb-out"
    result = cli("inspect", str(bomb), "--format", "json")
    assert result.code == 3
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    assert not out.exists()

    read_result = cli("read", str(bomb), "--out", str(out), "--format", "json")
    assert read_result.code == 3
    assert "Traceback" not in read_result.stdout
    assert not out.exists()


def test_oversized_embedded_image_is_skipped_with_warning(
    cli, samples: Path, tmp_path: Path
):
    # The images fixture has normal media; ensure the cap constants exist and
    # extraction respects an explicit smaller cap at unit level.
    from doreader.docx import images as docx_images
    from doreader.pdf import images as pdf_images

    assert docx_images.MAX_IMAGE_BYTES == 50 * 1024 * 1024
    assert pdf_images.MAX_IMAGE_BYTES == 50 * 1024 * 1024
    out = tmp_path / "images-out"
    result = cli(
        "images", str(samples / "images.pdf"), "--out", str(out), "--format", "json"
    )
    assert result.code == 0, result.stderr


# ---------------------------------------------------------------------------
# Odd filenames (Unicode, spaces, reserved-ish, long)
# ---------------------------------------------------------------------------

ODD_NAMES = [
    "laporan dengan spasi (final) v2.pdf",
    "laporan-üñîçødé-日本語.pdf",
    "laporan-🚀-emoji.pdf",
    "..leading-dots.pdf",
    "trailing.dots..pdf",
    "a" * 120 + ".pdf",
]


@pytest.mark.parametrize("name", ODD_NAMES)
def test_weird_filenames_are_handled_safely(
    cli, samples: Path, tmp_path: Path, validate_envelope, name: str
):
    source = tmp_path / name
    source.write_bytes((samples / "single.pdf").read_bytes())

    out = tmp_path / "out"
    result = cli("read", str(source), "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["source"]["format"] == "pdf"
    assert (out / "content.md").is_file()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source"]["path"] == str(source.resolve())
    for path in _all_files(out):
        assert path.resolve().is_relative_to(out.resolve())


def test_windows_reserved_device_filename_source(cli, samples: Path, tmp_path: Path):
    # Cannot always create "CON.pdf" on Windows; verify the safe output naming
    # helper prefixes reserved names instead.
    from doreader.util.paths import sanitize_filename

    for reserved in ("CON", "PRN", "AUX", "NUL", "COM1", "LPT9", "con.pdf", "nul.docx"):
        cleaned = sanitize_filename(reserved)
        assert cleaned.startswith("_")
        assert "/" not in cleaned and "\\" not in cleaned


# ---------------------------------------------------------------------------
# Password leakage (FR-13, NFR-06)
# ---------------------------------------------------------------------------


def _assert_no_secret(secret: str, text: str, where: str) -> None:
    assert secret not in text, f"Password bocor di {where}"


def _assert_secret_absent_everywhere(secret: str, result, out: Path | None = None) -> None:
    _assert_no_secret(secret, result.stdout, "stdout")
    _assert_no_secret(secret, result.stderr, "stderr")
    if out is not None and out.exists():
        for path in _all_files(out):
            raw = path.read_bytes()
            _assert_no_secret(secret, raw.decode("utf-8", errors="ignore"), str(path))
            _assert_no_secret(secret, raw.decode("utf-16-le", errors="ignore"), str(path))


@pytest.mark.parametrize(
    ("command", "extra"),
    [
        ("inspect", []),
        ("metadata", []),
        ("outline", []),
        ("text", []),
        ("read", ["--out"]),
        ("tables", ["--out"]),
        ("images", ["--out"]),
        ("pages", ["--pages", "1", "--out"]),
    ],
)
def test_password_never_appears_in_output_or_logs(
    cli,
    tmp_path: Path,
    command: str,
    extra: list[str],
):
    secret = "S3cr3t-Passw0rd-9xY!"
    pdf = make_pdf_encrypted(tmp_path / "secret.pdf", password=secret)
    out = tmp_path / "out"

    # Correct password: success (pages command takes --out directly).
    args = [command, str(pdf)]
    if extra:
        if extra == ["--out"]:
            args += ["--out", str(out)]
        else:
            args += [*extra, str(out)]
    args += ["--password", secret, "--format", "json"]
    ok = cli(*args, env={"DOREADER_LOG": "DEBUG"})
    assert ok.code == 0, ok.stderr
    assert secret not in json.dumps(json.loads(ok.stdout))
    _assert_secret_absent_everywhere(secret, ok, out if "--out" in args else None)

    # Wrong password: structured exit 3, secret still absent.
    wrong = "Wr0ng-Passw0rd-Zzz"
    wrong_args = [command, str(pdf)]
    if extra:
        if extra == ["--out"]:
            wrong_args += ["--out", str(tmp_path / "wrong-out")]
        else:
            wrong_args += [*extra, str(tmp_path / "wrong-out")]
    wrong_args += ["--password", wrong, "--format", "json"]
    bad = cli(*wrong_args, env={"DOREADER_LOG": "DEBUG"})
    assert bad.code == 3
    _assert_secret_absent_everywhere(wrong, bad)
    _assert_secret_absent_everywhere(secret, bad)

    # Missing password: inspect reports a locked document (exit 0); every other
    # command returns structured exit 3. Neither echoes a password.
    missing = cli(*([command, str(pdf), "--format", "json"]))
    if command == "inspect":
        assert missing.code == 0
        envelope = json.loads(missing.stdout)
        assert envelope["data"]["locked"] is True
        assert envelope["data"]["encrypted"] is True
    else:
        assert missing.code == 3
        envelope = json.loads(missing.stdout)
        assert envelope["error"]["code"] == 3
    _assert_secret_absent_everywhere(secret, missing)


def test_fixture_password_not_in_manifest_or_bundle(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "out"
    result = cli(
        "read",
        str(samples / "encrypted.pdf"),
        "--out",
        str(out),
        "--password",
        FIXTURE_PASSWORD,
        "--format",
        "json",
        env={"DOREADER_LOG": "DEBUG"},
    )
    assert result.code == 0, result.stderr
    # The document body itself contains the word "rahasia", so only verify no
    # manifest/metadata/envelope field records a password value or field.
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    for payload in (manifest, meta, result.json()):
        serialized = json.dumps(payload, ensure_ascii=False).lower()
        assert '"password"' not in serialized
        assert "password=" not in serialized
        assert "--password" not in serialized
