"""OCR result cache keyed by file hash + page + OCR parameters (FR-35)."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger("doreader")

CACHE_FILENAME = ".ocr-cache.json"
CACHE_SCHEMA_VERSION = "1.0"


def make_cache_key(
    *,
    sha256: str,
    page: int,
    dpi: int,
    lang: str,
    backend: str,
) -> str:
    """Deterministic cache key for one page + OCR parameters."""

    raw = f"v1|{sha256}|page={page}|dpi={dpi}|lang={lang}|backend={backend}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class OcrCache:
    """Small JSON cache stored inside the output directory (never outside ``--out``)."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory).resolve()
        self.path = self.directory / CACHE_FILENAME
        self._entries: dict[str, dict[str, Any]] = {}
        self._dirty = False
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.debug("Cache OCR tidak terbaca, diabaikan: %s", self.path)
            return
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if isinstance(entries, dict):
            self._entries = {
                str(key): dict(value)
                for key, value in entries.items()
                if isinstance(value, dict)
            }

    def get(self, key: str) -> dict[str, Any] | None:
        entry = self._entries.get(key)
        if not entry:
            return None
        if not isinstance(entry.get("text"), str):
            return None
        try:
            float(entry.get("confidence"))
        except (TypeError, ValueError):
            return None
        return dict(entry)

    def set(self, key: str, entry: dict[str, Any]) -> None:
        self._entries[key] = dict(entry)
        self._dirty = True

    def save(self) -> None:
        if not self._dirty:
            return
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": CACHE_SCHEMA_VERSION,
                "entries": dict(sorted(self._entries.items())),
            }
            self.path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            self._dirty = False
        except OSError as exc:  # cache must never break OCR
            logger.debug("Gagal menulis cache OCR %s: %s", self.path, exc)
