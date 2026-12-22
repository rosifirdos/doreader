"""Batch pipeline: discover inputs, process bundles, write manifest (E7).

The per-document work always goes through :func:`pipeline.read.run_read_pipeline`,
the same function behind ``doreader read``, so a batch bundle is identical to a
single ``read`` bundle (single source of truth).
"""

from __future__ import annotations

import copy
import glob as glob_module
import json
import logging
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..detect import FORMAT_LABELS, detect_file
from ..result import (
    SCHEMA_VERSION,
    CommandOutput,
    DoreaderError,
    ExitCode,
    UsageError,
)
from ..util.paths import default_out_dir, ensure_within, resolve_input, safe_join, sanitize_filename
from ..util.slug import slugify, unique_slug
from ..util.text import DEFAULT_MAX_CHARS
from .manifest import write_json_file
from .read import run_read_pipeline

logger = logging.getLogger("doreader")

VALID_TASKS: tuple[str, ...] = ("text", "tables", "metadata", "images", "ocr")
DEFAULT_TASKS: tuple[str, ...] = ("text", "tables", "metadata")
BATCH_DEFAULT_OUT_SLUG = "batch"
_GLOB_MAGIC = ("*", "?", "[")


@dataclass(frozen=True)
class BatchTaskOptions:
    """Options derived from ``--tasks`` and passed to the shared read pipeline."""

    tasks: tuple[str, ...]
    content_enabled: bool
    tables_enabled: bool
    metadata_enabled: bool
    images_enabled: bool
    ocr_mode: str
    ocr_images: bool
    lang: str


def parse_tasks(spec: str) -> list[str]:
    """Validate/normalise a comma-separated ``--tasks`` value."""

    raw = (spec or "").strip()
    if not raw:
        raise UsageError(
            "--tasks tidak boleh kosong.",
            hint=f"Gunakan daftar dipisah koma dari: {', '.join(VALID_TASKS)}.",
            next=["doreader batch --help"],
        )
    tasks: list[str] = []
    unknown: list[str] = []
    for part in raw.split(","):
        name = part.strip().lower()
        if not name:
            continue
        if name not in VALID_TASKS:
            unknown.append(name)
            continue
        if name not in tasks:
            tasks.append(name)
    if unknown:
        unique_unknown = list(dict.fromkeys(unknown))
        raise UsageError(
            f"Tugas batch tidak dikenal: {', '.join(unique_unknown)}.",
            hint=f"Tugas yang valid: {', '.join(VALID_TASKS)}.",
            next=["doreader batch --help"],
            details={"unknown": unique_unknown, "valid": list(VALID_TASKS)},
        )
    if not tasks:
        raise UsageError(
            "--tasks tidak berisi tugas yang valid.",
            hint=f"Gunakan daftar dipisah koma dari: {', '.join(VALID_TASKS)}.",
            next=["doreader batch --help"],
        )
    return tasks


def build_task_options(
    tasks: list[str] | tuple[str, ...], *, lang: str = "id+en"
) -> BatchTaskOptions:
    """Map ``--tasks`` to flags for the shared read pipeline.

    OCR ``auto`` stays active whenever ``text`` or ``ocr`` is requested (FR-62):
    scanned pages are OCR'd automatically when a backend is available, and
    ``read`` still succeeds with a warning when it is not. ``ocr`` together with
    ``images`` enables image OCR for DOCX.
    """

    normalized = tuple(tasks)
    content_enabled = "text" in normalized
    images_enabled = "images" in normalized
    ocr_requested = "ocr" in normalized
    return BatchTaskOptions(
        tasks=normalized,
        content_enabled=content_enabled,
        tables_enabled="tables" in normalized,
        metadata_enabled="metadata" in normalized,
        images_enabled=images_enabled,
        ocr_mode="auto" if (content_enabled or ocr_requested) else "never",
        ocr_images=images_enabled and ocr_requested,
        lang=lang,
    )


def _has_glob_magic(token: str) -> bool:
    return any(char in token for char in _GLOB_MAGIC)


def _input_key(value: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(value)))


def _files_in_dir(
    directory: Path, *, recursive: bool, exclude_root: Path | None = None
) -> list[Path]:
    excluded = exclude_root.resolve() if exclude_root is not None else None
    if excluded is not None and directory.resolve() == excluded:
        return []
    results: list[Path] = []
    if recursive:
        for current, dirs, files in os.walk(directory):
            current_path = Path(current)
            if excluded is not None:
                dirs[:] = [
                    name
                    for name in dirs
                    if (current_path / name).resolve() != excluded
                ]
            results.extend((current_path / name).resolve() for name in files)
    else:
        results.extend(path.resolve() for path in directory.iterdir() if path.is_file())
    return results


def _is_output_artifact(path: Path, out_root: Path) -> bool:
    """True for the batch manifest or files inside an existing bundle folder."""

    out_resolved = out_root.resolve()
    try:
        relative = path.resolve().relative_to(out_resolved)
    except ValueError:
        return False
    if len(relative.parts) == 1 and relative.name == "manifest.json":
        return True
    if len(relative.parts) < 2:
        return False
    # A direct child of the output root containing manifest.json is a bundle.
    bundle_manifest = out_resolved / relative.parts[0] / "manifest.json"
    return bundle_manifest.is_file()


def discover_inputs(
    inputs: list[str] | tuple[str, ...],
    *,
    recursive: bool = False,
    exclude_root: Path | None = None,
) -> list[Path]:
    """Expand files, folders and glob patterns into a deterministic sorted list."""

    if not inputs:
        raise UsageError(
            "Minimal satu INPUT diperlukan untuk batch.",
            hint="Berikan file, folder, atau pola glob.",
            next=["doreader batch --help"],
        )
    collected: list[Path] = []
    for raw in inputs:
        token = str(raw)
        expanded = os.path.expanduser(token)
        if _has_glob_magic(token):
            matches = glob_module.glob(expanded, recursive=recursive)
            if not matches:
                raise UsageError(
                    f"Pola glob tidak cocok dengan file apa pun: {token}",
                    hint="Periksa pola glob atau berikan path file/folder langsung.",
                    next=["doreader batch --help"],
                )
            for match in sorted(matches):
                candidate = resolve_input(match)
                if candidate.is_dir():
                    collected.extend(
                        _files_in_dir(
                            candidate, recursive=recursive, exclude_root=exclude_root
                        )
                    )
                elif candidate.is_file():
                    collected.append(candidate)
            continue
        candidate = resolve_input(expanded)
        if not candidate.exists():
            raise UsageError(
                f"Input tidak ditemukan: {candidate}",
                hint="Periksa kembali path file, folder, atau pola glob yang diberikan.",
                next=["doreader batch --help"],
            )
        if candidate.is_dir():
            collected.extend(
                _files_in_dir(candidate, recursive=recursive, exclude_root=exclude_root)
            )
        else:
            collected.append(candidate)

    unique: list[Path] = []
    seen: set[str] = set()
    for path in collected:
        resolved = path.resolve()
        if exclude_root is not None and _is_output_artifact(resolved, exclude_root):
            continue
        key = _input_key(resolved)
        if key in seen:
            continue
        seen.add(key)
        unique.append(resolved)
    if not unique:
        raise UsageError(
            "Tidak ada file yang ditemukan dari INPUT yang diberikan.",
            hint="Pastikan folder berisi file atau gunakan --recursive untuk subfolder.",
            next=["doreader batch --help"],
        )
    return sorted(unique, key=lambda path: str(path))


def _valid_reused_slug(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    if value in (".", "..") or "/" in value or "\\" in value:
        return False
    return sanitize_filename(value) == value


def assign_slugs(
    files: list[Path],
    *,
    existing_entries: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Assign deterministic unique slugs. Return ``(slugs_by_key, reused_entries)``.

    Existing manifest entries keep their slug (and completed entries are
    reused) so ``--resume`` preserves previous bundles. New inputs get the
    ``slugify(stem)`` base with ``-2``, ``-3`` suffixes on conflicts.
    """

    existing = existing_entries or {}
    slugs: dict[str, str] = {}
    taken: set[str] = set()
    reused: dict[str, dict[str, Any]] = {}
    for path in files:
        key = _input_key(path)
        old = existing.get(key)
        if old is None:
            continue
        old_slug = old.get("slug")
        if _valid_reused_slug(old_slug) and old_slug not in taken:
            slugs[key] = old_slug
            taken.add(old_slug)
            # Only completed bundles are reused. Skipped/failed files are
            # re-evaluated cheaply on resume (they may have been fixed).
            if old.get("status") == "ok":
                reused[key] = old
    for path in files:
        key = _input_key(path)
        if key in slugs:
            continue
        base = slugify(path.stem)
        slug = unique_slug(base, taken)
        slugs[key] = slug
        taken.add(slug)
    return slugs, reused


def _load_existing_entries(
    manifest_path: Path, *, expected_tasks: list[str]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    warnings: list[str] = []
    if not manifest_path.is_file():
        return {}, warnings
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        warnings.append("Manifest lama tidak dapat dibaca; semua file diproses ulang.")
        return {}, warnings
    if not isinstance(payload, dict) or not isinstance(payload.get("files"), list):
        warnings.append("Manifest lama tidak valid; semua file diproses ulang.")
        return {}, warnings
    previous_tasks = payload.get("tasks")
    if isinstance(previous_tasks, list) and list(previous_tasks) != list(expected_tasks):
        warnings.append(
            "Daftar tugas berbeda dari manifest lama; semua file diproses ulang."
        )
        return {}, warnings
    entries: dict[str, dict[str, Any]] = {}
    for item in payload["files"]:
        if isinstance(item, dict) and isinstance(item.get("input"), str):
            entries[_input_key(item["input"])] = item
    return entries, warnings


def _elapsed_ms(started: float) -> int:
    return max(0, int(round((time.perf_counter() - started) * 1000)))


def _base_entry(path: Path, slug: str) -> dict[str, Any]:
    return {
        "input": str(path),
        "slug": slug,
        "format": None,
        "status": "failed",
        "outputs": {},
        "warnings": [],
        "error": None,
        "duration_ms": 0,
    }


def _internal_error(exc: Exception) -> dict[str, Any]:
    error = DoreaderError(
        f"Terjadi kesalahan internal: {type(exc).__name__}: {exc}",
        code=ExitCode.UNEXPECTED,
        hint="Jalankan ulang dengan DOREADER_LOG=DEBUG untuk detail, lalu laporkan bug.",
        next=["doreader doctor"],
    )
    return error.to_dict()


def _cleanup_bundle(bundle_dir: Path) -> None:
    try:
        if bundle_dir.is_dir():
            shutil.rmtree(bundle_dir)
        elif bundle_dir.exists():
            bundle_dir.unlink()
    except OSError:  # pragma: no cover - best effort cleanup
        logger.debug("Gagal membersihkan bundle gagal: %s", bundle_dir)


def _process_file(
    path: Path,
    slug: str,
    *,
    out_root: Path,
    options: BatchTaskOptions,
) -> dict[str, Any]:
    started = time.perf_counter()
    entry = _base_entry(path, slug)
    try:
        detection = detect_file(path)
    except DoreaderError as exc:
        entry["error"] = exc.to_dict()
        entry["duration_ms"] = _elapsed_ms(started)
        return entry
    except Exception as exc:  # noqa: BLE001 - batch must not crash on one file
        logger.debug("Deteksi gagal untuk %s", path, exc_info=True)
        entry["error"] = _internal_error(exc)
        entry["duration_ms"] = _elapsed_ms(started)
        return entry

    entry["format"] = detection.format
    if not detection.supported:
        label = FORMAT_LABELS.get(detection.format, detection.format)
        entry["status"] = "skipped"
        entry["warnings"] = [
            f"Format '{detection.format}' ({label}) tidak didukung; file dilewati."
        ]
        entry["error"] = None
        entry["duration_ms"] = _elapsed_ms(started)
        return entry

    bundle_dir: Path | None = None
    try:
        bundle_dir = safe_join(out_root, slug)
        ensure_within(out_root, bundle_dir)
        # Start from a clean bundle folder so re-runs / --resume cannot leave
        # stale artifacts behind and --jobs 1/4 stay byte-identical.
        _cleanup_bundle(bundle_dir)
        output = run_read_pipeline(
            detection,
            out_dir=bundle_dir,
            ocr_mode=options.ocr_mode,
            lang=options.lang,
            tables_enabled=options.tables_enabled,
            images_enabled=options.images_enabled,
            metadata_enabled=options.metadata_enabled,
            content_enabled=options.content_enabled,
            ocr_images=options.ocr_images,
            max_chars=DEFAULT_MAX_CHARS,
        )
        data = output.data if isinstance(output.data, dict) else {}
        if output.status == "ok":
            entry["status"] = "ok"
            entry["outputs"] = dict(data.get("outputs") or {})
            entry["warnings"] = list(output.warnings)
            entry["error"] = None
        else:
            entry["status"] = "failed"
            entry["outputs"] = {}
            entry["warnings"] = list(output.warnings)
            entry["error"] = {
                "code": int(ExitCode.UNEXPECTED),
                "message": "Pipeline read mengembalikan status non-ok.",
                "hint": "Jalankan perintah 'doreader read' untuk file ini.",
                "next": [f'doreader read "{path}" --format json'],
                "details": None,
            }
            if bundle_dir is not None:
                _cleanup_bundle(bundle_dir)
    except DoreaderError as exc:
        entry["status"] = "failed"
        entry["outputs"] = {}
        entry["warnings"] = []
        entry["error"] = exc.to_dict()
        if bundle_dir is not None:
            _cleanup_bundle(bundle_dir)
    except Exception as exc:  # noqa: BLE001 - one broken file cannot abort batch
        logger.debug("Pemrosesan batch gagal untuk %s", path, exc_info=True)
        entry["status"] = "failed"
        entry["outputs"] = {}
        entry["warnings"] = []
        entry["error"] = _internal_error(exc)
        if bundle_dir is not None:
            _cleanup_bundle(bundle_dir)
    entry["duration_ms"] = _elapsed_ms(started)
    return entry


def _not_processed_entry(path: Path, slug: str, *, failed_input: Path) -> dict[str, Any]:
    entry = _base_entry(path, slug)
    entry["status"] = "skipped"
    try:
        entry["format"] = detect_file(path).format
    except Exception:  # noqa: BLE001 - informational only
        entry["format"] = None
    entry["warnings"] = [
        f"Tidak diproses karena --fail-fast setelah kegagalan: {failed_input}"
    ]
    entry["error"] = None
    return entry


def _run_entries(
    files: list[Path],
    slugs: dict[str, str],
    reused: dict[str, dict[str, Any]],
    *,
    out_root: Path,
    options: BatchTaskOptions,
    jobs: int,
    stop_on_first_failure: bool,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any] | None] = [None] * len(files)
    pending: list[tuple[int, Path, str]] = []
    for index, path in enumerate(files):
        key = _input_key(path)
        old = reused.get(key)
        if old is not None:
            entries[index] = copy.deepcopy(old)
        else:
            pending.append((index, path, slugs[key]))

    if stop_on_first_failure:
        # Sequential to guarantee a deterministic stop point.
        for position, (index, path, slug) in enumerate(pending):
            entry = _process_file(path, slug, out_root=out_root, options=options)
            entries[index] = entry
            if entry["status"] == "failed":
                for later_index, later_path, later_slug in pending[position + 1 :]:
                    if entries[later_index] is None:
                        entries[later_index] = _not_processed_entry(
                            later_path, later_slug, failed_input=path
                        )
                break
    elif jobs == 1 or len(pending) <= 1:
        for index, path, slug in pending:
            entries[index] = _process_file(path, slug, out_root=out_root, options=options)
    else:
        max_workers = min(jobs, len(pending))
        with ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="doreader-batch"
        ) as pool:
            futures = {
                pool.submit(_process_file, path, slug, out_root=out_root, options=options): (
                    index,
                    path,
                    slug,
                )
                for index, path, slug in pending
            }
            for future in as_completed(futures):
                index, path, slug = futures[future]
                try:
                    entries[index] = future.result()
                except Exception as exc:  # noqa: BLE001 - defensive, worker catches
                    entry = _base_entry(path, slug)
                    entry["error"] = _internal_error(exc)
                    entries[index] = entry
    return [entry for entry in entries if entry is not None]


def _add_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _quote_arg(value: str) -> str:
    return f'"{value}"' if any(char.isspace() for char in value) else value


def _build_next_steps(
    *,
    entries: list[dict[str, Any]],
    raw_inputs: list[str] | tuple[str, ...],
    out_root: Path,
    tasks: tuple[str, ...],
    recursive: bool,
) -> list[str]:
    next_steps: list[str] = []
    failed = [entry for entry in entries if entry["status"] == "failed"]
    for entry in failed:
        for step in (entry.get("error") or {}).get("next") or []:
            _add_unique(next_steps, str(step))
        _add_unique(next_steps, f'doreader inspect "{entry["input"]}" --format json')
    if failed:
        parts = ["doreader batch"]
        parts.extend(_quote_arg(str(item)) for item in raw_inputs)
        parts.extend(
            [
                "--out",
                f'"{out_root}"',
                "--tasks",
                ",".join(tasks),
                "--resume",
            ]
        )
        if recursive:
            parts.append("--recursive")
        parts.extend(["--format", "json"])
        _add_unique(next_steps, " ".join(parts))
    return next_steps


def _render_batch_markdown(manifest: dict[str, Any]) -> str:
    totals = manifest["totals"]
    lines = [
        f"doreader batch - {totals['total']} file: {totals['ok']} ok, "
        f"{totals['failed']} gagal, {totals['skipped']} dilewati",
        f"Output   : {manifest['out_dir']}",
        f"Manifest : {manifest['manifest']}",
        f"Tugas    : {', '.join(manifest['tasks'])}",
    ]
    for entry in manifest["files"]:
        if entry["status"] == "ok":
            lines.append(f"- [ok] {entry['input']} -> {entry['slug']}")
        elif entry["status"] == "failed":
            error = entry.get("error") or {}
            lines.append(
                f"- [failed] {entry['input']}: {error.get('message', 'gagal')} "
                f"(kode {error.get('code')})"
            )
        else:
            reason = (entry.get("warnings") or ["dilewati"])[0]
            lines.append(f"- [skipped] {entry['input']}: {reason}")
    if manifest["warnings"]:
        lines.append("Peringatan:")
        lines.extend(f"- {warning}" for warning in manifest["warnings"])
    if manifest["next"]:
        lines.append("Langkah berikutnya:")
        lines.extend(f"- {step}" for step in manifest["next"])
    return "\n".join(lines) + "\n"


def run_batch_command(
    *,
    inputs: list[str] | tuple[str, ...],
    out_dir: str | None = None,
    tasks_spec: str = ",".join(DEFAULT_TASKS),
    jobs: int = 1,
    resume: bool = False,
    recursive: bool = False,
    continue_on_error: bool = True,
    fail_fast: bool = False,
    lang: str = "id+en",
) -> CommandOutput:
    """Handler for ``doreader batch <inputs...>`` (E7)."""

    if not isinstance(jobs, int) or jobs < 1:
        raise UsageError(
            f"--jobs harus berupa bilangan bulat >= 1: {jobs!r}.",
            hint="Contoh: --jobs 4.",
            next=["doreader batch --help"],
        )
    tasks = parse_tasks(tasks_spec)
    options = build_task_options(tasks, lang=lang)
    raw_inputs = [str(item) for item in inputs]

    out_root = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else default_out_dir(BATCH_DEFAULT_OUT_SLUG)
    )
    if out_root.exists() and not out_root.is_dir():
        raise UsageError(
            f"--out bukan folder: {out_root}",
            hint="Berikan path folder untuk output batch.",
            next=["doreader batch --help"],
        )

    files = discover_inputs(raw_inputs, recursive=recursive, exclude_root=out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    batch_started = time.perf_counter()
    manifest_path = out_root / "manifest.json"
    existing_entries: dict[str, dict[str, Any]] = {}
    batch_warnings: list[str] = []
    if resume:
        existing_entries, batch_warnings = _load_existing_entries(
            manifest_path, expected_tasks=tasks
        )

    slugs, reused = assign_slugs(files, existing_entries=existing_entries)
    stop_on_first_failure = bool(fail_fast or not continue_on_error)
    entries = _run_entries(
        files,
        slugs,
        reused,
        out_root=out_root,
        options=options,
        jobs=jobs,
        stop_on_first_failure=stop_on_first_failure,
    )

    ok_count = sum(1 for entry in entries if entry["status"] == "ok")
    failed_count = sum(1 for entry in entries if entry["status"] == "failed")
    skipped_count = sum(1 for entry in entries if entry["status"] == "skipped")
    wall_ms = _elapsed_ms(batch_started)
    status = "partial" if failed_count else "ok"

    errors: list[dict[str, Any]] = []
    for entry in entries:
        if entry["status"] != "failed" or not isinstance(entry.get("error"), dict):
            continue
        error = entry["error"]
        errors.append(
            {
                "input": entry["input"],
                "slug": entry["slug"],
                "code": error.get("code"),
                "message": error.get("message"),
                "hint": error.get("hint", ""),
                "next": list(error.get("next") or []),
                "details": error.get("details"),
            }
        )

    next_steps = _build_next_steps(
        entries=entries,
        raw_inputs=raw_inputs,
        out_root=out_root,
        tasks=tuple(tasks),
        recursive=recursive,
    )
    totals = {
        "total": len(entries),
        "ok": ok_count,
        "failed": failed_count,
        "skipped": skipped_count,
        "duration_ms": wall_ms,
    }
    summary = {
        "total": len(entries),
        "ok": ok_count,
        "failed": failed_count,
        "skipped": skipped_count,
        "tasks": list(tasks),
        "status": status,
        "duration_ms": wall_ms,
    }
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": "batch",
        "status": status,
        "out_dir": str(out_root),
        "manifest": str(manifest_path),
        "tasks": list(tasks),
        "totals": totals,
        "summary": summary,
        "files": entries,
        "errors": errors,
        "warnings": list(batch_warnings),
        "next": list(next_steps),
    }
    write_json_file(manifest_path, manifest)

    return CommandOutput(
        data=manifest,
        markdown=_render_batch_markdown(manifest),
        source=None,
        warnings=list(batch_warnings),
        next=next_steps,
        status=status,
    )
