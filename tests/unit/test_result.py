"""Unit tests for the output contract (result.py)."""

from __future__ import annotations

import json

import pytest
from doreader.result import (
    COMMAND_NAMES,
    SCHEMA_VERSION,
    CapabilityUnavailableError,
    CommandOutput,
    DoreaderError,
    ExitCode,
    MissingDependencyError,
    SourceInfo,
    UnsupportedInputError,
    UsageError,
    make_envelope,
    render_error_markdown,
    render_json,
)

from doreader import __version__


def test_exit_code_values_match_prd():
    assert int(ExitCode.OK) == 0
    assert int(ExitCode.UNEXPECTED) == 1
    assert int(ExitCode.USAGE) == 2
    assert int(ExitCode.UNSUPPORTED) == 3
    assert int(ExitCode.PARTIAL) == 4
    assert int(ExitCode.MISSING_DEPENDENCY) == 5


def test_command_names_cover_prd_cli():
    assert COMMAND_NAMES == (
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
    )
    assert SCHEMA_VERSION == "1.0"
    assert __version__ == "1.0.0"


def test_doreader_error_fields_and_serialisation():
    err = DoreaderError(
        "sesuatu gagal",
        code=3,
        hint="coba lagi",
        next=["doreader doctor"],
        details={"x": 1},
    )
    assert err.code == 3
    assert err.message == "sesuatu gagal"
    assert err.hint == "coba lagi"
    assert err.next == ["doreader doctor"]
    assert err.to_dict() == {
        "code": 3,
        "message": "sesuatu gagal",
        "hint": "coba lagi",
        "next": ["doreader doctor"],
        "details": {"x": 1},
    }
    assert str(err) == "sesuatu gagal"


def test_doreader_error_defaults():
    err = DoreaderError("boom")
    payload = err.to_dict()
    assert payload["code"] == 1
    assert payload["hint"] == ""
    assert payload["next"] == []
    assert payload["details"] is None


@pytest.mark.parametrize(
    ("error_cls", "expected"),
    [
        (UsageError, 2),
        (UnsupportedInputError, 3),
        (MissingDependencyError, 5),
        (CapabilityUnavailableError, 5),
    ],
)
def test_error_subclasses_map_to_exit_codes(error_cls, expected):
    err = error_cls("pesan", hint="petunjuk", next=["doreader doctor"])
    assert err.code == expected
    assert err.to_dict()["code"] == expected
    assert err.to_dict()["next"] == ["doreader doctor"]


def test_source_info_to_dict():
    source = SourceInfo(path="C:/x.pdf", format="pdf", size_bytes=12, sha256="a" * 64)
    assert source.to_dict() == {
        "path": "C:/x.pdf",
        "format": "pdf",
        "size_bytes": 12,
        "sha256": "a" * 64,
    }
    assert SourceInfo().to_dict() == {
        "path": None,
        "format": None,
        "size_bytes": None,
        "sha256": None,
    }


def test_make_envelope_ok_shape():
    env = make_envelope(
        "doctor",
        status="ok",
        data={"core_ready": True},
        warnings=["w"],
        next=["n"],
    )
    assert env == {
        "schema_version": "1.0",
        "command": "doctor",
        "status": "ok",
        "source": None,
        "data": {"core_ready": True},
        "warnings": ["w"],
        "next": ["n"],
        "error": None,
    }
    # Independent copies, not shared list references
    env["warnings"].append("baru")
    assert env["warnings"] == ["w", "baru"]


def test_make_envelope_error_shape():
    err = UnsupportedInputError(
        "format salah",
        hint="konversi",
        next=["doreader doctor"],
        details={"format": "text"},
        source=SourceInfo(path="C:/a.txt", format="text", size_bytes=3, sha256="b" * 64),
    )
    env = make_envelope("inspect", status="error", source=err.source, next=err.next, error=err)
    assert env["status"] == "error"
    assert env["data"] is None
    assert env["source"]["format"] == "text"
    assert env["error"]["code"] == 3
    assert env["next"] == ["doreader doctor"]


def test_make_envelope_rejects_unknown_status():
    with pytest.raises(ValueError):
        make_envelope("doctor", status="sukses")


def test_render_json_is_utf8_without_escaping():
    env = make_envelope("doctor", status="ok", data={"pesan": "Halaman—ü"})
    rendered = render_json(env)
    assert json.loads(rendered) == env
    assert "Halaman—ü" in rendered


def test_render_error_markdown_contains_fields():
    err = UsageError("argumen salah", hint="lihat --help", next=["doreader --help"])
    text = render_error_markdown(err)
    assert "doreader: ERROR (kode 2)" in text
    assert "argumen salah" in text
    assert "Petunjuk  : lihat --help" in text
    assert "  - doreader --help" in text
    assert text.endswith("\n")


def test_render_error_markdown_accepts_dict_and_omits_empty_sections():
    text = render_error_markdown({"code": 1, "message": "boom", "hint": "", "next": []})
    assert text == "doreader: ERROR (kode 1)\nPesan     : boom\n"


def test_command_output_defaults():
    out = CommandOutput(data={"a": 1}, markdown="ok\n")
    assert out.status == "ok"
    assert out.warnings == []
    assert out.next == []
    assert out.source is None
