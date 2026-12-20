"""JSON Schema validation tests for the output envelope (PRD Bagian 6.5)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from doreader.result import (
    SCHEMA_VERSION,
    SourceInfo,
    UnsupportedInputError,
    UsageError,
    make_envelope,
    render_json,
)
from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parent / "envelope.schema.json"

PRD_SAMPLE_ENVELOPE = {
    "schema_version": "1.0",
    "command": "inspect",
    "status": "ok",
    "source": {
        "path": "D:\\docs\\laporan.pdf",
        "format": "pdf",
        "size_bytes": 482113,
        "sha256": "a" * 64,
    },
    "data": {"format": "pdf", "pages": 12},
    "warnings": [],
    "next": ["doreader read \"D:\\docs\\laporan.pdf\" --out D:\\docs\\.doreader\\laporan --tables"],
}


def _errors(schema, instance):
    return list(Draft202012Validator(schema).iter_errors(instance))


def test_schema_file_is_valid_draft_2020_12():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"].endswith("2020-12/schema")
    assert schema["properties"]["schema_version"]["const"] == SCHEMA_VERSION


def test_prd_sample_envelope_validates(schema):
    assert _errors(schema, PRD_SAMPLE_ENVELOPE) == []


def test_envelopes_cover_all_commands(schema):
    for command in schema["properties"]["command"]["enum"]:
        envelope = make_envelope(
            command,
            status="ok",
            data={},
            source=SourceInfo(path="C:/x.pdf", format="pdf", size_bytes=1, sha256="0" * 64),
        )
        assert _errors(schema, envelope) == []


def test_valid_ok_error_and_partial_envelopes(schema):
    ok = make_envelope(
        "doctor",
        status="ok",
        data={"core_ready": True},
        warnings=["OCR belum terpasang"],
        next=["pip install -r requirements-ocr.txt"],
    )
    partial = make_envelope(
        "inspect",
        status="partial",
        data={"files": [], "total": 2, "supported": 1, "failed": 1},
        warnings=["Gagal: x"],
        next=["doreader inspect a.pdf"],
    )
    err = UnsupportedInputError(
        "Format tidak didukung",
        hint="Konversi ke PDF",
        next=["doreader doctor"],
        details={"format": "text"},
        source=SourceInfo(path="C:/a.txt", format="text", size_bytes=3, sha256="b" * 64),
    )
    error = make_envelope(
        "inspect", status="error", source=err.source, next=err.next, error=err
    )
    for envelope in (ok, partial, error):
        assert _errors(schema, envelope) == []
        # Round-trips through the JSON renderer unchanged.
        assert json.loads(render_json(envelope)) == envelope


def test_error_envelope_without_source_validates(schema):
    err = UsageError("argumen salah", hint="lihat --help", next=["doreader --help"])
    envelope = make_envelope("read", status="error", next=err.next, error=err)
    assert envelope["source"] is None
    assert _errors(schema, envelope) == []


def _valid_error():
    err = UsageError("argumen salah", hint="lihat --help", next=["doreader --help"])
    return make_envelope("read", status="error", next=err.next, error=err)


def _valid_ok():
    return make_envelope("doctor", status="ok", data={"core_ready": True})


def _mutate(envelope, **changes):
    result = copy.deepcopy(envelope)
    result.update(changes)
    return result


@pytest.mark.parametrize(
    "mutation",
    [
        lambda e: _mutate(e, schema_version="2.0"),
        lambda e: _mutate(e, schema_version="1.0", command="tidak-ada"),
        lambda e: _mutate(e, status="sukses"),
        lambda e: _mutate(e, field_asing="x"),
        lambda e: {k: v for k, v in e.items() if k != "warnings"},
        lambda e: {k: v for k, v in e.items() if k != "next"},
        lambda e: {k: v for k, v in e.items() if k != "source"},
        lambda e: _mutate(e, warnings="bukan list"),
        lambda e: _mutate(e, warnings=[1, 2]),
        lambda e: _mutate(e, next="doreader doctor"),
        lambda e: _mutate(e, source={"path": "x", "format": "pdf", "size_bytes": 1}),
        lambda e: _mutate(
            e, source={"path": "x", "format": "pdf", "size_bytes": -1, "sha256": "a" * 64}
        ),
        lambda e: _mutate(
            e, source={"path": "x", "format": "pdf", "size_bytes": 1, "sha256": "bukan-hex"}
        ),
        lambda e: _mutate(
            e,
            source={
                "path": "x",
                "format": "pdf",
                "size_bytes": 1,
                "sha256": "a" * 64,
                "extra": 1,
            },
        ),
    ],
)
def test_invalid_success_envelopes_are_rejected(schema, mutation):
    assert _errors(schema, mutation(_valid_ok())) != []


@pytest.mark.parametrize(
    "mutation",
    [
        lambda e: _mutate(e, error=None),
        lambda e: _mutate(e, error={"code": 0, "message": "x", "hint": "", "next": []}),
        lambda e: _mutate(e, error={"code": 6, "message": "x", "hint": "", "next": []}),
        lambda e: _mutate(e, error={"code": 2, "message": "", "hint": "", "next": []}),
        lambda e: _mutate(e, error={"code": 2, "hint": "", "next": []}),
        lambda e: _mutate(e, error={"code": 2, "message": "x", "hint": "", "next": "a"}),
        lambda e: _mutate(e, error={"code": 2, "message": "x", "hint": "", "next": [], "extra": 1}),
        lambda e: _mutate(e, data={"tidak": "boleh"}),
        lambda e: _mutate(e, status="ok"),
    ],
)
def test_invalid_error_envelopes_are_rejected(schema, mutation):
    assert _errors(schema, mutation(_valid_error())) != []


def test_ok_envelope_cannot_carry_error(schema):
    err = UsageError("x")
    bad = _mutate(_valid_ok(), error=err.to_dict())
    assert _errors(schema, bad) != []
