"""Page range parsing for ``--pages`` (syntax: ``1,3-5,9``)."""

from __future__ import annotations

import re

from ..result import UsageError

_PAGE_TOKEN_RE = re.compile(r"^(\d+)(?:\s*-\s*(\d+))?$")
_PAGE_SYNTAX_HINT = "Gunakan sintaks --pages seperti 1,3-5,9 (nomor halaman mulai dari 1)."


def parse_page_spec(spec: str | None, page_count: int) -> list[int]:
    """Parse a 1-based page selection into a list of unique page numbers.

    ``None`` selects every page. Ranges are inclusive and expanded in the order
    written by the caller, so ``--pages 5,2`` yields ``[5, 2]``; repeated pages
    are returned only once (first occurrence wins). Raises :class:`UsageError`
    (exit code 2) for malformed or out-of-range specs.
    """

    if page_count < 0:
        page_count = 0
    if spec is None:
        return list(range(1, page_count + 1))
    if not spec.strip():
        raise UsageError(
            "Rentang --pages kosong.",
            hint=_PAGE_SYNTAX_HINT,
        )
    if page_count == 0:
        raise UsageError(
            "Dokumen tidak memiliki halaman yang dapat dipilih.",
            hint="Pastikan file tidak kosong atau rusak.",
        )

    selected: list[int] = []
    seen: set[int] = set()
    for raw_token in spec.split(","):
        token = raw_token.strip()
        if not token:
            raise UsageError(
                f"Rentang halaman tidak valid: {spec!r} (ada bagian kosong di antara koma).",
                hint=_PAGE_SYNTAX_HINT,
            )
        match = _PAGE_TOKEN_RE.match(token)
        if not match:
            raise UsageError(
                f"Rentang halaman tidak valid: {token!r}.",
                hint=_PAGE_SYNTAX_HINT,
            )
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) is not None else start
        if start < 1 or end < 1:
            raise UsageError(
                f"Nomor halaman harus mulai dari 1: {token!r}.",
                hint=_PAGE_SYNTAX_HINT,
            )
        if start > end:
            raise UsageError(
                f"Rentang halaman terbalik: {token!r} (awal lebih besar dari akhir).",
                hint=_PAGE_SYNTAX_HINT,
            )
        if end > page_count:
            raise UsageError(
                f"Halaman {end} di luar jangkauan: dokumen memiliki {page_count} halaman.",
                hint=f"Gunakan nomor halaman 1-{page_count}.",
            )
        for page in range(start, end + 1):
            if page not in seen:
                seen.add(page)
                selected.append(page)
    return selected


def format_page_list(pages: list[int] | tuple[int, ...]) -> str:
    """Format page numbers compactly: ``3, 4, 7`` or ``1-12, 15`` for long runs."""

    ordered = sorted(set(pages))
    if not ordered:
        return ""
    runs: list[str] = []
    start = prev = ordered[0]
    for page in ordered[1:]:
        if page == prev + 1:
            prev = page
            continue
        runs.append(f"{start}-{prev}" if start != prev else str(start))
        start = prev = page
    runs.append(f"{start}-{prev}" if start != prev else str(start))
    joined = ", ".join(runs)
    if len(ordered) <= 12:
        return ", ".join(str(page) for page in ordered)
    return joined


def format_page_spec(pages: list[int] | tuple[int, ...]) -> str:
    """Format pages as a compact ``--pages`` argument (no spaces), preserving order."""

    ordered = list(pages)
    if not ordered:
        return ""
    if ordered == sorted(ordered):
        runs: list[str] = []
        start = prev = ordered[0]
        for page in ordered[1:]:
            if page == prev + 1:
                prev = page
                continue
            runs.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = page
        runs.append(f"{start}-{prev}" if start != prev else str(start))
        return ",".join(runs)
    return ",".join(str(page) for page in ordered)
