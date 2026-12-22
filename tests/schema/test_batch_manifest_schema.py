"""JSON Schema validation tests for the batch manifest (E7, FR-63, FR-67)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parent / "batch-manifest.schema.json"


def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _errors(schema, instance):
    return list(Draft202012Validator(schema).iter_errors(instance))


def _ok_entry():
    return {
        "input": "D:\\docs\\sample.pdf",
        "slug": "sample",
        "format": "pdf",
        "status": "ok",
        "outputs": {
            "bundle": "D:\\out\\sample",
            "content": "D:\\out\\sample\\content.md",
            "meta": "D:\\out\\sample\\meta.json",
            "manifest": "D:\\out\\sample\\manifest.json",
            "tables_json": "D:\\out\\sample\\tables\\tables.json",
            "tables": ["D:\\out\\sample\\tables\\table-001.csv"],
            "images_json": None,
            "images": [],
            "ocr": None,
        },
        "warnings": [],
        "error": None,
        "duration_ms": 120,
    }


def _manifest(files=None, status="ok"):
    return {
        "schema_version": "1.0",
        "command": "batch",
        "status": status,
        "out_dir": "D:\\out",
        "manifest": "D:\\out\\manifest.json",
        "tasks": ["text", "tables", "metadata"],
        "totals": {
            "total": len(files or []),
            "ok": len(files or []),
            "failed": 0,
            "skipped": 0,
            "duration_ms": 130,
        },
        "summary": {
            "total": len(files or []),
            "ok": len(files or []),
            "failed": 0,
            "skipped": 0,
            "tasks": ["text", "tables", "metadata"],
            "status": status,
            "duration_ms": 130,
        },
        "files": files if files is not None else [_ok_entry()],
        "errors": [],
        "warnings": [],
        "next": [],
    }


def test_batch_manifest_schema_is_valid_draft_2020_12():
    schema = _schema()
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"].endswith("2020-12/schema")
    assert schema["properties"]["schema_version"]["const"] == "1.0"


def test_valid_batch_manifest_with_ok_failed_skipped_entries():
    failed = {
        "input": "D:\\docs\\corrupt.pdf",
        "slug": "corrupt",
        "format": "pdf",
        "status": "failed",
        "outputs": {},
        "warnings": [],
        "error": {
            "code": 3,
            "message": "PDF rusak",
            "hint": "Minta salinan utuh.",
            "next": ["doreader doctor"],
            "details": {"format": "pdf", "reason": "corrupt"},
        },
        "duration_ms": 5,
    }
    skipped = {
        "input": "D:\\docs\\notes.txt",
        "slug": "notes",
        "format": "text",
        "status": "skipped",
        "outputs": {},
        "warnings": ["Format 'text' tidak didukung; file dilewati."],
        "error": None,
        "duration_ms": 1,
    }
    manifest = _manifest([_ok_entry(), failed, skipped], status="partial")
    manifest["totals"] = {
        "total": 3,
        "ok": 1,
        "failed": 1,
        "skipped": 1,
        "duration_ms": 130,
    }
    manifest["summary"].update(total=3, ok=1, failed=1, skipped=1, status="partial")
    manifest["errors"] = [
        {
            "input": failed["input"],
            "slug": failed["slug"],
            **failed["error"],
        }
    ]
    assert _errors(_schema(), manifest) == []


def test_invalid_batch_manifests_are_rejected():
    schema = _schema()
    base = _manifest()

    def mutate(change):
        candidate = copy.deepcopy(base)
        change(candidate)
        return candidate

    bad_candidates = [
        mutate(lambda m: m.update(command="read")),
        mutate(lambda m: m.update(schema_version="2.0")),
        mutate(lambda m: m.update(status="partial")),
        mutate(lambda m: m.update(tasks=[])),
        mutate(lambda m: m.update(tasks=["text", "text"])),
        mutate(lambda m: m.update(tasks=["bogus"])),
        mutate(lambda m: m["totals"].update(total=-1)),
        mutate(lambda m: m.pop("summary")),
        mutate(lambda m: m.pop("errors")),
        mutate(lambda m: m["files"][0].update(slug="../escape")),
        mutate(lambda m: m["files"][0].update(status="sukses")),
        mutate(lambda m: m["files"][0].update(status="ok", error={"code": 3})),
        mutate(lambda m: m["files"][0].update(status="failed", error=None)),
        mutate(lambda m: m["files"][0].update(status="skipped", outputs={})),
        mutate(lambda m: m["files"][0]["outputs"].pop("bundle")),
        mutate(lambda m: m["files"][0].pop("duration_ms")),
        mutate(lambda m: m["files"][0].update(extra=1)),
    ]
    for candidate in bad_candidates:
        assert _errors(schema, candidate) != [], candidate
