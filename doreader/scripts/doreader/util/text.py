"""Token-efficiency helpers: character limits with an explicit truncation marker."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_MAX_CHARS = 40_000
DEFAULT_TRUNCATION_HINT = "Gunakan --pages atau baca artefak lengkap di folder output."


@dataclass(frozen=True)
class TruncatedText:
    """Result of applying a character limit to text."""

    text: str
    truncated: bool
    original_chars: int
    limit: int


def truncate_text(
    text: str,
    max_chars: int = DEFAULT_MAX_CHARS,
    *,
    hint: str | None = None,
) -> TruncatedText:
    """Limit ``text`` to ``max_chars`` characters.

    When truncation happens an explicit marker (with original length and an
    optional continuation hint) is appended after the kept prefix. The limit
    applies to the kept content, not to the marker.
    """

    if max_chars < 1:
        raise ValueError("max_chars harus >= 1")
    original = len(text)
    if original <= max_chars:
        return TruncatedText(text=text, truncated=False, original_chars=original, limit=max_chars)
    kept = text[:max_chars]
    effective_hint = DEFAULT_TRUNCATION_HINT if hint is None else hint
    tail = f" {effective_hint}" if effective_hint else ""
    marker = (
        f"\n\n[... terpotong: menampilkan {len(kept)} dari {original} karakter.{tail}]"
    )
    return TruncatedText(
        text=kept + marker,
        truncated=True,
        original_chars=original,
        limit=max_chars,
    )
