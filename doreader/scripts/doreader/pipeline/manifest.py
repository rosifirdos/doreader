"""Bundle manifest helpers (single-document manifest and deterministic JSON writer)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..detect import Detection
from ..result import SCHEMA_VERSION


def write_json_file(path: str | Path, payload: Any) -> Path:
    """Write deterministic UTF-8 JSON (``\\n`` line endings) and return the path."""

    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return target


def build_bundle_manifest(
    *,
    detection: Detection,
    bundle_dir: Path,
    outputs: dict[str, Any],
    counts: dict[str, Any],
    warnings: list[str],
    next_steps: list[str],
    status: str = "ok",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the ``manifest.json`` contract for a single-document bundle."""

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": "read",
        "status": status,
        "source": detection.to_source().to_dict(),
        "output_dir": str(bundle_dir),
        "outputs": outputs,
        "counts": counts,
        "warnings": list(warnings),
        "next": list(next_steps),
    }
    if extra:
        for key, value in extra.items():
            manifest.setdefault(key, value)
    return manifest
