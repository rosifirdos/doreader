"""Integration tests: ``doreader batch`` (E7, FR-60..FR-68)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

NO_OCR = {"DOREADER_OCR_BACKEND": "none"}
BATCH_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent
    / "schema"
    / "batch-manifest.schema.json"
)


def _validate_batch_manifest(manifest: dict[str, Any]) -> None:
    schema = json.loads(BATCH_SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema).iter_errors(manifest),
        key=lambda err: list(err.path),
    )
    assert not errors, "Manifest batch tidak valid: " + "; ".join(
        f"{list(err.path)}: {err.message}" for err in errors
    )


def _batch(cli, *args: str, env: dict[str, str] | None = None):
    merged = dict(NO_OCR)
    if env:
        merged.update(env)
    return cli("batch", *args, env=merged)


def _copy(samples: Path, name: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(samples / name, dest)
    return dest


def _strip_durations(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip_durations(item)
            for key, item in value.items()
            if key != "duration_ms"
        }
    if isinstance(value, list):
        return [_strip_durations(item) for item in value]
    return value


def _normalize_string(value: str, roots: list[Path]) -> str:
    for root in roots:
        for variant in (
            str(root),
            str(root).replace("\\", "/"),
            str(root).replace("\\", "\\\\"),
        ):
            if variant:
                value = value.replace(variant, "<OUT>")
    return value


def _normalize_json(value: Any, roots: list[Path]) -> Any:
    if isinstance(value, str):
        return _normalize_string(value, roots)
    if isinstance(value, dict):
        return {
            key: _normalize_json(item, roots)
            for key, item in value.items()
            if key != "duration_ms"
        }
    if isinstance(value, list):
        return [_normalize_json(item, roots) for item in value]
    return value


def _normalize_bytes(raw: bytes, roots: list[Path]) -> Any:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    return _normalize_string(text, roots)


def _artifact_tree(root: Path, roots: list[Path]) -> dict[str, Any]:
    tree: dict[str, Any] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        if path.suffix.lower() == ".json":
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                tree[relative] = _normalize_bytes(raw, roots)
            else:
                tree[relative] = _normalize_json(payload, roots)
        else:
            tree[relative] = _normalize_bytes(raw, roots)
    return tree


def _entry_by_input(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["input"]: entry for entry in manifest["files"]}


def _manifest_for(result) -> dict[str, Any]:
    envelope = result.json()
    manifest_path = Path(envelope["data"]["manifest"])
    on_disk = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert on_disk == envelope["data"]
    _validate_batch_manifest(on_disk)
    return on_disk


def test_batch_ten_mixed_fixtures_manifest_and_summary(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    names = [
        "sample.pdf",
        "tables.pdf",
        "scan.pdf",
        "sample.docx",
        "rich.docx",
        "images.docx",
        "corrupt.pdf",
        "notes.txt",
        "empty.pdf",
        "legacy.doc",
    ]
    expected_status = {
        "sample.pdf": "ok",
        "tables.pdf": "ok",
        "scan.pdf": "ok",
        "sample.docx": "ok",
        "rich.docx": "ok",
        "images.docx": "ok",
        "corrupt.pdf": "failed",
        "notes.txt": "skipped",
        "empty.pdf": "skipped",
        "legacy.doc": "skipped",
    }
    out = tmp_path / "batch-out"

    # Deliberately shuffled input order: manifest must still be sorted by path.
    shuffled = [str(samples / name) for name in reversed(names)]
    result = _batch(cli, *shuffled, "--out", str(out), "--format", "json")
    assert result.code == 4, result.stderr
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "batch"
    assert envelope["status"] == "partial"
    assert envelope["source"] is None
    assert envelope["error"] is None

    manifest = _manifest_for(result)
    assert manifest["schema_version"] == "1.0"
    assert manifest["command"] == "batch"
    assert manifest["status"] == "partial"
    assert manifest["tasks"] == ["text", "tables", "metadata"]
    assert manifest["out_dir"] == str(out.resolve())
    assert manifest["manifest"] == str((out / "manifest.json").resolve())
    assert manifest["totals"] == {
        "total": 10,
        "ok": 6,
        "failed": 1,
        "skipped": 3,
        "duration_ms": manifest["totals"]["duration_ms"],
    }
    assert manifest["totals"]["duration_ms"] >= 0
    assert manifest["summary"]["total"] == 10
    assert manifest["summary"]["ok"] == 6
    assert manifest["summary"]["failed"] == 1
    assert manifest["summary"]["skipped"] == 3
    assert manifest["summary"]["tasks"] == ["text", "tables", "metadata"]
    assert manifest["summary"]["status"] == "partial"

    files = manifest["files"]
    assert len(files) == 10
    sorted_inputs = sorted(str((samples / name).resolve()) for name in names)
    assert [entry["input"] for entry in files] == sorted_inputs
    assert len({entry["slug"] for entry in files}) == 10

    by_input = _entry_by_input(manifest)
    for name in names:
        entry = by_input[str((samples / name).resolve())]
        assert set(entry) >= {
            "input",
            "slug",
            "format",
            "status",
            "outputs",
            "warnings",
            "error",
            "duration_ms",
        }
        assert entry["status"] == expected_status[name]
        assert isinstance(entry["warnings"], list)
        assert isinstance(entry["duration_ms"], int)
        assert entry["duration_ms"] >= 0
        bundle = out / entry["slug"]
        if entry["status"] == "ok":
            assert entry["error"] is None
            assert entry["format"] in ("pdf", "docx")
            assert Path(entry["outputs"]["bundle"]) == bundle.resolve()
            assert (bundle / "manifest.json").is_file()
            assert (bundle / "content.md").is_file()
            assert (bundle / "meta.json").is_file()
        elif entry["status"] == "failed":
            assert entry["format"] == "pdf"
            assert entry["outputs"] == {}
            assert entry["error"]["code"] == 3
            assert entry["error"]["message"]
            assert entry["error"]["hint"]
            assert entry["error"]["next"]
            assert not bundle.exists()
        else:
            assert entry["outputs"] == {}
            assert entry["error"] is None
            assert entry["warnings"]

    assert len(manifest["errors"]) == 1
    error = manifest["errors"][0]
    corrupt_path = str((samples / "corrupt.pdf").resolve())
    assert error["input"] == corrupt_path
    assert error["slug"] == by_input[corrupt_path]["slug"]
    assert error["code"] == 3
    assert error["message"] == by_input[corrupt_path]["error"]["message"]

    # Markdown summary reports the same totals and file lines.
    md_out = tmp_path / "batch-md"
    md_result = _batch(
        cli,
        str(samples / "sample.pdf"),
        str(samples / "notes.txt"),
        "--out",
        str(md_out),
    )
    assert md_result.code == 0, md_result.stderr
    assert md_result.stderr == ""
    assert "doreader batch - 2 file: 1 ok, 0 gagal, 1 dilewati" in md_result.stdout
    assert "[ok]" in md_result.stdout
    assert "[skipped]" in md_result.stdout
    assert str(md_out.resolve()) in md_result.stdout
    assert "Manifest :" in md_result.stdout


def test_single_corrupt_file_exit_4_others_complete_and_error_recorded(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "out"
    result = _batch(
        cli,
        str(samples / "sample.pdf"),
        str(samples / "corrupt.pdf"),
        str(samples / "sample.docx"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 4
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "partial"
    manifest = envelope["data"]
    statuses = {Path(entry["input"]).name: entry["status"] for entry in manifest["files"]}
    assert statuses == {
        "sample.docx": "ok",
        "corrupt.pdf": "failed",
        "sample.pdf": "ok",
    }
    assert manifest["totals"]["ok"] == 2
    assert manifest["totals"]["failed"] == 1
    assert manifest["totals"]["skipped"] == 0
    assert len(manifest["errors"]) == 1
    assert "corrupt.pdf" in manifest["errors"][0]["input"]
    for entry in manifest["files"]:
        if entry["status"] == "ok":
            assert Path(entry["outputs"]["manifest"]).is_file()
    assert not (out / "corrupt").exists()


def test_batch_resume_skips_completed_and_reprocesses_fixed_file(
    cli, samples: Path, tmp_path: Path
):
    docs = tmp_path / "docs"
    good_pdf = _copy(samples, "sample.pdf", docs / "good.pdf")
    good_docx = _copy(samples, "sample.docx", docs / "also.docx")
    broken = _copy(samples, "corrupt.pdf", docs / "broken.pdf")
    out = tmp_path / "out"

    first = _batch(cli, str(docs), "--out", str(out), "--format", "json")
    assert first.code == 4
    manifest_before = _manifest_for(first)
    statuses_before = {
        Path(entry["input"]).name: entry["status"] for entry in manifest_before["files"]
    }
    assert statuses_before == {"also.docx": "ok", "broken.pdf": "failed", "good.pdf": "ok"}
    assert len(manifest_before["errors"]) == 1

    by_name_before = {
        Path(entry["input"]).name: entry for entry in manifest_before["files"]
    }
    good_bundle_manifest = out / by_name_before["good.pdf"]["slug"] / "manifest.json"
    docx_bundle_manifest = out / by_name_before["also.docx"]["slug"] / "manifest.json"
    good_mtime = good_bundle_manifest.stat().st_mtime_ns
    docx_mtime = docx_bundle_manifest.stat().st_mtime_ns
    good_duration = by_name_before["good.pdf"]["duration_ms"]
    docx_duration = by_name_before["also.docx"]["duration_ms"]

    # Fix the corrupt file and resume: only the previously failed file runs.
    shutil.copyfile(samples / "sample.pdf", broken)
    second = _batch(
        cli, str(docs), "--out", str(out), "--resume", "--format", "json"
    )
    assert second.code == 0, second.stderr
    manifest_after = _manifest_for(second)
    assert manifest_after["status"] == "ok"
    assert manifest_after["totals"]["ok"] == 3
    assert manifest_after["totals"]["failed"] == 0
    assert manifest_after["errors"] == []
    by_name_after = {Path(entry["input"]).name: entry for entry in manifest_after["files"]}
    assert by_name_after["broken.pdf"]["status"] == "ok"
    assert by_name_after["broken.pdf"]["slug"] == by_name_before["broken.pdf"]["slug"]
    assert Path(by_name_after["broken.pdf"]["outputs"]["content"]).is_file()

    # Completed bundles were not rewritten or reprocessed.
    assert good_bundle_manifest.stat().st_mtime_ns == good_mtime
    assert docx_bundle_manifest.stat().st_mtime_ns == docx_mtime
    assert by_name_after["good.pdf"]["duration_ms"] == good_duration
    assert by_name_after["also.docx"]["duration_ms"] == docx_duration
    assert [entry["input"] for entry in manifest_after["files"]] == [
        entry["input"] for entry in manifest_before["files"]
    ]
    assert good_pdf and good_docx  # paths used above


def test_batch_manifest_order_is_deterministic_across_input_orders(
    cli, samples: Path, tmp_path: Path
):
    first_out = tmp_path / "order-one"
    second_out = tmp_path / "order-two"
    paths = [
        str(samples / "sample.docx"),
        str(samples / "sample.pdf"),
        str(samples / "notes.txt"),
    ]
    first = _batch(
        cli, paths[1], paths[2], paths[0], "--out", str(first_out), "--format", "json"
    )
    second = _batch(
        cli, paths[0], paths[1], paths[2], "--out", str(second_out), "--format", "json"
    )
    assert first.code == 0
    assert second.code == 0
    first_order = [entry["input"] for entry in first.json()["data"]["files"]]
    second_order = [entry["input"] for entry in second.json()["data"]["files"]]
    assert first_order == second_order == sorted(paths)


def test_batch_jobs_4_matches_jobs_1_excluding_durations(
    cli, samples: Path, tmp_path: Path
):
    out_one = tmp_path / "jobs-1"
    out_four = tmp_path / "jobs-4"
    inputs = [
        str(samples / "sample.pdf"),
        str(samples / "tables.pdf"),
        str(samples / "sample.docx"),
        str(samples / "rich.docx"),
        str(samples / "notes.txt"),
    ]
    first = _batch(
        cli, *inputs, "--out", str(out_one), "--jobs", "1", "--format", "json"
    )
    second = _batch(
        cli, *inputs, "--out", str(out_four), "--jobs", "4", "--format", "json"
    )
    assert first.code == 0, first.stderr
    assert second.code == 0, second.stderr

    tree_one = _artifact_tree(out_one, [out_one])
    tree_four = _artifact_tree(out_four, [out_four])
    assert set(tree_one) == set(tree_four)
    for relative in sorted(tree_one):
        assert tree_one[relative] == tree_four[relative], relative

    manifest_one = _strip_durations(
        _normalize_json(
            json.loads((out_one / "manifest.json").read_text(encoding="utf-8")),
            [out_one],
        )
    )
    manifest_four = _strip_durations(
        _normalize_json(
            json.loads((out_four / "manifest.json").read_text(encoding="utf-8")),
            [out_four],
        )
    )
    assert manifest_one == manifest_four


def test_batch_duplicate_basenames_get_unique_slugs_without_overwrite(
    cli, samples: Path, tmp_path: Path
):
    root = tmp_path / "docs"
    report_a = _copy(samples, "sample.pdf", root / "a" / "report.pdf")
    report_b = _copy(samples, "tables.pdf", root / "b" / "report.pdf")
    report_c = _copy(samples, "sample.docx", root / "c" / "report.docx")
    out = tmp_path / "out"
    before = {path: path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}

    result = _batch(cli, str(root), "--recursive", "--out", str(out), "--format", "json")
    assert result.code == 0, result.stderr
    manifest = _manifest_for(result)
    by_name = {Path(entry["input"]).parent.name: entry for entry in manifest["files"]}
    assert {entry["slug"] for entry in by_name.values()} == {
        "report",
        "report-2",
        "report-3",
    }
    assert len({entry["outputs"]["bundle"] for entry in by_name.values()}) == 3

    source_by_slug = {entry["slug"]: entry["input"] for entry in by_name.values()}
    assert source_by_slug[by_name["a"]["slug"]] == str(report_a.resolve())
    assert source_by_slug[by_name["b"]["slug"]] == str(report_b.resolve())
    assert source_by_slug[by_name["c"]["slug"]] == str(report_c.resolve())

    contents = []
    for entry in by_name.values():
        bundle = out / entry["slug"]
        bundle_manifest = json.loads(
            (bundle / "manifest.json").read_text(encoding="utf-8")
        )
        assert bundle_manifest["source"]["path"] == entry["input"]
        contents.append((bundle / "content.md").read_text(encoding="utf-8"))
    assert len(set(contents)) == 3

    # No writes outside --out: input tree is byte-for-byte unchanged.
    after = {path: path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}
    assert after == before


def test_batch_tasks_select_artifacts_and_validate_usage(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out_meta = tmp_path / "meta-only"
    result = _batch(
        cli,
        str(samples / "sample.pdf"),
        str(samples / "sample.docx"),
        "--out",
        str(out_meta),
        "--tasks",
        "metadata",
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    manifest = _manifest_for(result)
    assert manifest["tasks"] == ["metadata"]
    for entry in manifest["files"]:
        bundle = out_meta / entry["slug"]
        assert (bundle / "meta.json").is_file()
        assert not (bundle / "content.md").exists()
        assert not (bundle / "tables").exists()
        assert not (bundle / "images").exists()
        assert entry["outputs"]["content"] is None
        assert entry["outputs"]["meta"] is not None
        assert entry["outputs"]["tables"] == []
        assert entry["outputs"]["tables_json"] is None
        assert entry["outputs"]["ocr"] is None

    out_images = tmp_path / "images"
    result_images = _batch(
        cli,
        str(samples / "images.pdf"),
        "--out",
        str(out_images),
        "--tasks",
        "text,images,metadata",
        "--format",
        "json",
    )
    assert result_images.code == 0, result_images.stderr
    manifest_images = _manifest_for(result_images)
    entry = manifest_images["files"][0]
    bundle = out_images / entry["slug"]
    assert (bundle / "content.md").is_file()
    assert (bundle / "meta.json").is_file()
    assert (bundle / "images" / "images.json").is_file()
    assert not (bundle / "tables").exists()
    assert entry["outputs"]["images"]
    assert entry["outputs"]["tables_json"] is None

    bad_tasks = _batch(
        cli,
        str(samples / "sample.pdf"),
        "--out",
        str(tmp_path / "bad"),
        "--tasks",
        "text,bogus",
        "--format",
        "json",
    )
    assert bad_tasks.code == 2
    bad_envelope = validate_envelope(bad_tasks.json())
    assert bad_envelope["command"] == "batch"
    assert bad_envelope["status"] == "error"
    assert bad_envelope["error"]["code"] == 2
    assert bad_envelope["error"]["details"]["unknown"] == ["bogus"]

    bad_jobs = _batch(
        cli,
        str(samples / "sample.pdf"),
        "--out",
        str(tmp_path / "bad-jobs"),
        "--jobs",
        "0",
        "--format",
        "json",
    )
    assert bad_jobs.code == 2
    assert validate_envelope(bad_jobs.json())["error"]["code"] == 2


def test_batch_discovers_folder_recursive_and_glob(
    cli, samples: Path, tmp_path: Path
):
    docs = tmp_path / "docs"
    _copy(samples, "sample.pdf", docs / "top.pdf")
    _copy(samples, "sample.docx", docs / "nested" / "inner.docx")
    (docs / "notes.txt").write_text("bukan dokumen\n", encoding="utf-8")

    out_flat = tmp_path / "flat"
    flat = _batch(cli, str(docs), "--out", str(out_flat), "--format", "json")
    assert flat.code == 0
    flat_names = {Path(entry["input"]).name for entry in flat.json()["data"]["files"]}
    assert flat_names == {"top.pdf", "notes.txt"}

    out_recursive = tmp_path / "recursive"
    recursive = _batch(
        cli,
        str(docs),
        "--recursive",
        "--out",
        str(out_recursive),
        "--format",
        "json",
    )
    assert recursive.code == 0
    recursive_names = {
        Path(entry["input"]).name for entry in recursive.json()["data"]["files"]
    }
    assert recursive_names == {"top.pdf", "notes.txt", "inner.docx"}

    out_glob = tmp_path / "glob"
    glob_result = _batch(
        cli,
        (docs / "*.pdf").as_posix(),
        "--out",
        str(out_glob),
        "--format",
        "json",
    )
    assert glob_result.code == 0
    glob_files = glob_result.json()["data"]["files"]
    assert [Path(entry["input"]).name for entry in glob_files] == ["top.pdf"]


def test_batch_fail_fast_stops_after_first_failed_file(
    cli, samples: Path, tmp_path: Path
):
    docs = tmp_path / "docs"
    _copy(samples, "corrupt.pdf", docs / "a-broken.pdf")
    _copy(samples, "sample.pdf", docs / "b-good.pdf")
    _copy(samples, "sample.docx", docs / "c-good.docx")

    out_continue = tmp_path / "continue"
    continued = _batch(
        cli, str(docs), "--out", str(out_continue), "--format", "json"
    )
    assert continued.code == 4
    statuses = {
        Path(entry["input"]).name: entry["status"]
        for entry in continued.json()["data"]["files"]
    }
    assert statuses == {
        "a-broken.pdf": "failed",
        "b-good.pdf": "ok",
        "c-good.docx": "ok",
    }

    out_fast = tmp_path / "fast"
    fast = _batch(
        cli,
        str(docs),
        "--out",
        str(out_fast),
        "--fail-fast",
        "--format",
        "json",
    )
    assert fast.code == 4
    manifest = _manifest_for(fast)
    statuses_fast = {
        Path(entry["input"]).name: entry["status"] for entry in manifest["files"]
    }
    assert statuses_fast == {
        "a-broken.pdf": "failed",
        "b-good.pdf": "skipped",
        "c-good.docx": "skipped",
    }
    assert manifest["totals"] == {
        "total": 3,
        "ok": 0,
        "failed": 1,
        "skipped": 2,
        "duration_ms": manifest["totals"]["duration_ms"],
    }
    skipped_entries = [
        entry for entry in manifest["files"] if entry["status"] == "skipped"
    ]
    for entry in skipped_entries:
        assert entry["outputs"] == {}
        assert entry["error"] is None
        assert any("--fail-fast" in warning for warning in entry["warnings"])
        assert not (out_fast / entry["slug"]).exists()

    out_no_continue = tmp_path / "no-continue"
    no_continue = _batch(
        cli,
        str(docs),
        "--out",
        str(out_no_continue),
        "--no-continue-on-error",
        "--format",
        "json",
    )
    assert no_continue.code == 4
    statuses_nc = {
        Path(entry["input"]).name: entry["status"]
        for entry in no_continue.json()["data"]["files"]
    }
    assert statuses_nc["a-broken.pdf"] == "failed"
    assert statuses_nc["b-good.pdf"] == "skipped"
    assert statuses_nc["c-good.docx"] == "skipped"


def test_batch_all_skipped_exits_zero(cli, samples: Path, tmp_path: Path):
    out = tmp_path / "skipped"
    result = _batch(
        cli,
        str(samples / "notes.txt"),
        str(samples / "empty.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert result.code == 0
    manifest = _manifest_for(result)
    assert manifest["status"] == "ok"
    assert manifest["totals"]["total"] == 2
    assert manifest["totals"]["ok"] == 0
    assert manifest["totals"]["failed"] == 0
    assert manifest["totals"]["skipped"] == 2
    assert manifest["errors"] == []


@pytest.mark.parametrize(
    ("fixture_name", "bundle_slug"),
    [("sample.pdf", "sample"), ("sample.docx", "sample")],
)
def test_batch_bundle_matches_read_pipeline_output(
    cli, samples: Path, tmp_path: Path, fixture_name: str, bundle_slug: str
):
    read_out = tmp_path / f"read-{fixture_name}"
    read_result = cli(
        "read",
        str(samples / fixture_name),
        "--out",
        str(read_out),
        "--format",
        "json",
        env=NO_OCR,
    )
    assert read_result.code == 0, read_result.stderr

    batch_out = tmp_path / f"batch-{fixture_name}"
    batch_result = _batch(
        cli,
        str(samples / fixture_name),
        "--out",
        str(batch_out),
        "--format",
        "json",
    )
    assert batch_result.code == 0, batch_result.stderr
    entry = batch_result.json()["data"]["files"][0]
    bundle_dir = batch_out / entry["slug"]
    assert entry["slug"] == bundle_slug

    read_tree = _artifact_tree(read_out, [read_out])
    batch_tree = _artifact_tree(bundle_dir, [bundle_dir])
    assert read_tree == batch_tree


def test_batch_help_and_default_out_safety(cli, samples: Path, tmp_path: Path):
    help_result = cli("batch", "--help")
    assert help_result.code == 0
    for flag in (
        "--out",
        "--tasks",
        "--jobs",
        "--resume",
        "--recursive",
        "--continue-on-error",
        "--fail-fast",
        "--format",
    ):
        assert flag in help_result.stdout

    blocked_out = tmp_path / "not-a-dir"
    blocked_out.write_text("file", encoding="utf-8")
    result = _batch(
        cli,
        str(samples / "sample.pdf"),
        "--out",
        str(blocked_out),
        "--format",
        "json",
    )
    assert result.code == 2
    envelope = result.json()
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 2
