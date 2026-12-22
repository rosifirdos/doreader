"""Unit tests for batch helpers: tasks, discovery, slugs and shared read pipeline (E7)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from doreader.detect import Detection
from doreader.pipeline.batch import (
    assign_slugs,
    build_task_options,
    discover_inputs,
    parse_tasks,
)
from doreader.pipeline.read import run_read_pipeline
from doreader.result import CommandOutput, UsageError


def _touch(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path.resolve())))


def _detection(path: Path, fmt: str) -> Detection:
    extension = path.suffix.lower()
    return Detection(
        path=path,
        format=fmt,
        supported=True,
        size_bytes=1,
        sha256="0" * 64,
        extension=extension,
        extension_ok=True,
    )


def test_parse_tasks_defaults_normalizes_and_dedupes():
    assert parse_tasks("text,tables,metadata") == ["text", "tables", "metadata"]
    assert parse_tasks(" TEXT , ocr,text, metadata ") == ["text", "ocr", "metadata"]


@pytest.mark.parametrize("spec", ["", "   ", ",", "text,bogus", "unknown"])
def test_parse_tasks_rejects_empty_and_unknown(spec):
    with pytest.raises(UsageError) as excinfo:
        parse_tasks(spec)
    assert excinfo.value.code == 2
    assert excinfo.value.hint
    assert excinfo.value.next


def test_parse_tasks_lists_unknown_names():
    with pytest.raises(UsageError) as excinfo:
        parse_tasks("text,foo,bar")
    details = excinfo.value.details or {}
    assert details["unknown"] == ["foo", "bar"]
    assert set(details["valid"]) == {"text", "tables", "metadata", "images", "ocr"}


def test_build_task_options_maps_tasks_to_shared_pipeline_flags():
    default = build_task_options(["text", "tables", "metadata"])
    assert default.tasks == ("text", "tables", "metadata")
    assert default.content_enabled is True
    assert default.tables_enabled is True
    assert default.metadata_enabled is True
    assert default.images_enabled is False
    assert default.ocr_mode == "auto"
    assert default.ocr_images is False

    metadata_only = build_task_options(["metadata"])
    assert metadata_only.content_enabled is False
    assert metadata_only.tables_enabled is False
    assert metadata_only.metadata_enabled is True
    assert metadata_only.ocr_mode == "never"

    images = build_task_options(["images"])
    assert images.images_enabled is True
    assert images.ocr_mode == "never"
    assert images.ocr_images is False

    ocr_images = build_task_options(["images", "ocr"], lang="en")
    assert ocr_images.images_enabled is True
    assert ocr_images.content_enabled is False
    assert ocr_images.ocr_mode == "auto"
    assert ocr_images.ocr_images is True
    assert ocr_images.lang == "en"


def test_discover_inputs_files_folders_recursive_and_dedupes(tmp_path: Path):
    root = tmp_path / "docs"
    top_pdf = _touch(root / "top.pdf")
    top_docx = _touch(root / "top.docx")
    notes = _touch(root / "notes.txt")
    nested = _touch(root / "sub" / "nested.pdf")

    flat = discover_inputs([str(root)])
    assert flat == sorted([top_pdf.resolve(), top_docx.resolve(), notes.resolve()])

    recursive = discover_inputs([str(root)], recursive=True)
    assert recursive == sorted(
        [top_pdf.resolve(), top_docx.resolve(), notes.resolve(), nested.resolve()]
    )

    # Duplicate explicit paths are collapsed, output order stays deterministic
    # regardless of the order inputs were provided.
    deduped = discover_inputs([str(top_docx), str(top_pdf), str(top_pdf)])
    assert deduped == sorted([top_pdf.resolve(), top_docx.resolve()])


def test_discover_inputs_glob_patterns(tmp_path: Path):
    root = tmp_path / "docs"
    top_pdf = _touch(root / "a.pdf")
    top_docx = _touch(root / "b.docx")
    nested = _touch(root / "sub" / "c.pdf")
    deep = _touch(root / "sub" / "deep" / "d.pdf")

    pattern = (root / "*.pdf").as_posix()
    assert discover_inputs([pattern]) == [top_pdf.resolve()]

    recursive_pattern = (root / "**" / "*.pdf").as_posix()
    assert discover_inputs([recursive_pattern], recursive=True) == sorted(
        [top_pdf.resolve(), nested.resolve(), deep.resolve()]
    )

    # Globs that match folders expand their files (recursively when asked).
    folder_pattern = (root / "*").as_posix()
    files = discover_inputs([folder_pattern])
    assert files == sorted([top_pdf.resolve(), top_docx.resolve(), nested.resolve()])
    all_files = discover_inputs([folder_pattern], recursive=True)
    assert all_files == sorted(
        [
            top_pdf.resolve(),
            top_docx.resolve(),
            nested.resolve(),
            deep.resolve(),
        ]
    )


def test_discover_inputs_errors_are_structured_usage_errors(tmp_path: Path):
    missing = tmp_path / "missing.pdf"
    with pytest.raises(UsageError):
        discover_inputs([str(missing)])

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(UsageError):
        discover_inputs([str(empty_dir)])

    with pytest.raises(UsageError):
        discover_inputs([str(tmp_path / "*.nothing")])

    with pytest.raises(UsageError):
        discover_inputs([])


def test_discover_inputs_excludes_previous_batch_outputs(tmp_path: Path):
    root = tmp_path / "work"
    pdf = _touch(root / "report.pdf")
    out = root / "out"
    _touch(out / "manifest.json", "{}")
    _touch(out / "report" / "manifest.json", "{}")
    _touch(out / "report" / "content.md", "old")

    # Output folder inside the input folder is pruned.
    assert discover_inputs([str(root)], recursive=True, exclude_root=out) == [
        pdf.resolve()
    ]

    # Out root being an ancestor of the inputs must not hide real inputs.
    nested_input = tmp_path / "project" / "docs" / "a.pdf"
    _touch(nested_input)
    project_out = tmp_path / "project"
    _touch(project_out / "a" / "manifest.json", "{}")
    found = discover_inputs(
        [str(tmp_path / "project" / "docs")],
        recursive=True,
        exclude_root=project_out,
    )
    assert found == [nested_input.resolve()]


def test_assign_slugs_is_deterministic_and_adds_numeric_suffixes(tmp_path: Path):
    files = [
        (tmp_path / "a" / "report.pdf").resolve(),
        (tmp_path / "b" / "report.pdf").resolve(),
        (tmp_path / "c" / "report.docx").resolve(),
    ]
    slugs, reused = assign_slugs(files)
    assert [slugs[_key(path)] for path in files] == ["report", "report-2", "report-3"]
    assert reused == {}


def test_assign_slugs_resume_preserves_slugs_and_only_reuses_ok(tmp_path: Path):
    ok_path = (tmp_path / "a" / "report.pdf").resolve()
    failed_path = (tmp_path / "b" / "report.pdf").resolve()
    new_path = (tmp_path / "c" / "report.pdf").resolve()
    existing = {
        _key(ok_path): {
            "input": str(ok_path),
            "slug": "report",
            "status": "ok",
        },
        _key(failed_path): {
            "input": str(failed_path),
            "slug": "report-2",
            "status": "failed",
        },
    }
    slugs, reused = assign_slugs(
        [ok_path, failed_path, new_path], existing_entries=existing
    )
    assert slugs[_key(ok_path)] == "report"
    assert slugs[_key(failed_path)] == "report-2"
    assert slugs[_key(new_path)] == "report-3"
    assert list(reused) == [_key(ok_path)]
    assert reused[_key(ok_path)]["status"] == "ok"


def test_assign_slugs_ignores_unsafe_existing_slugs(tmp_path: Path):
    path = (tmp_path / "report.pdf").resolve()
    existing = {
        _key(path): {
            "input": str(path),
            "slug": "../escape",
            "status": "ok",
        }
    }
    slugs, reused = assign_slugs([path], existing_entries=existing)
    assert slugs[_key(path)] == "report"
    assert reused == {}


def test_run_read_pipeline_dispatches_to_pdf_and_docx(monkeypatch, tmp_path: Path):
    pdf_calls: list[tuple[Detection, dict]] = []
    docx_calls: list[tuple[Detection, dict]] = []

    def fake_pdf(detection, **kwargs):
        pdf_calls.append((detection, kwargs))
        return CommandOutput(data={"format": "pdf"}, markdown="pdf")

    def fake_docx(detection, **kwargs):
        docx_calls.append((detection, kwargs))
        return CommandOutput(data={"format": "docx"}, markdown="docx")

    monkeypatch.setattr("doreader.pipeline.bundle.run_read_command", fake_pdf)
    monkeypatch.setattr(
        "doreader.pipeline.docx_bundle.run_read_docx_command", fake_docx
    )

    pdf_det = _detection(tmp_path / "a.pdf", "pdf")
    docx_det = _detection(tmp_path / "b.docx", "docx")
    result_pdf = run_read_pipeline(
        pdf_det,
        out_dir=tmp_path / "out-pdf",
        tables_enabled=False,
        metadata_enabled=False,
    )
    result_docx = run_read_pipeline(
        docx_det,
        out_dir=tmp_path / "out-docx",
        images_enabled=True,
        ocr_images=True,
        lang="en",
    )
    assert result_pdf.data == {"format": "pdf"}
    assert result_docx.data == {"format": "docx"}
    assert pdf_calls[0][0] is pdf_det
    assert pdf_calls[0][1]["tables_enabled"] is False
    assert pdf_calls[0][1]["metadata_enabled"] is False
    assert pdf_calls[0][1]["content_enabled"] is True
    assert docx_calls[0][0] is docx_det
    assert docx_calls[0][1]["images_enabled"] is True
    assert docx_calls[0][1]["ocr_images"] is True
    assert docx_calls[0][1]["lang"] == "en"
