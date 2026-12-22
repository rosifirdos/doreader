"""NFR-02/NFR-07 benchmark for doreader (E9).

Measures the real CLI on synthetic fixtures:

- ``inspect`` on several fixtures (< 1 s target)
- text extraction of a 100-page PDF (< 10 s target)
- read of a ~1 MB DOCX (< 3 s target)
- batch of 50 small files with ``--jobs 4`` (<= 60 s target)
- output token sizes: ``inspect`` <= ~400 tokens (chars/4 estimate) and
  ``read`` default content truncated at 40,000 characters

Writes ``tests/evals/reports/benchmark.json`` and ``benchmark.md``.

Usage::

    python tests/evals/benchmark.py --report-dir tests/evals/reports
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIXTURES_DIR = ROOT / "tests" / "fixtures"
ENTRYPOINT = ROOT / "doreader" / "scripts" / "doreader.py"

if str(FIXTURES_DIR) not in sys.path:
    sys.path.insert(0, str(FIXTURES_DIR))

import generate_fixtures  # noqa: E402

TARGETS = {
    "inspect_seconds": 1.0,
    "pdf_100_pages_text_seconds": 10.0,
    "docx_1mb_read_seconds": 3.0,
    "batch_50_files_jobs4_seconds": 60.0,
    # NFR-07 says "~400 token"; allow a 10% tolerance for the crude chars/4
    # estimate over the full JSON envelope (including paths and next steps).
    "inspect_estimated_tokens": 400,
    "inspect_estimated_tokens_max": 440,
    "read_default_chars": 40000,
}


def _make_1mb_docx(samples: Path, target: Path, target_bytes: int = 1_000_000) -> Path:
    """Build a valid ~1 MB DOCX from minimal.docx with uncompressed body XML."""

    paragraph_count = 5200
    sentence = (
        "Laporan sintetis tahunan berisi ringkasan anggaran, realisasi, "
        "catatan rapat, dan rencana tindak lanjut untuk pengujian performa."
    )
    paragraph = (
        '<w:p><w:r><w:t xml:space="preserve">'
        f"{sentence} Paragraf {{index}}."
        "</w:t></w:r></w:p>"
    )
    body = "".join(paragraph.format(index=i) for i in range(paragraph_count))
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body>'
        f"{body}"
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
        "</w:body></w:document>"
    ).encode()
    assert len(document_xml) >= target_bytes * 0.98
    source = samples / "minimal.docx"
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(
        target, "w", zipfile.ZIP_DEFLATED
    ) as dst:
        for item in src.infolist():
            if item.filename == "word/document.xml":
                dst.writestr(
                    item.filename, document_xml, compress_type=zipfile.ZIP_STORED
                )
            else:
                dst.writestr(item, src.read(item.filename))
    return target


def _make_dense_pdf(target: Path, pages: int = 90) -> Path:
    """Build a multi-page PDF whose text exceeds 40,000 characters."""

    import pymupdf

    line = (
        "Laporan sintetis padat berisi ringkasan anggaran, realisasi biaya, "
        "catatan rapat, dan rencana tindak lanjut untuk pengujian batas token."
    )
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        for row in range(9):
            page.insert_text(
                (40, 60 + row * 26),
                f"Halaman {number} baris {row + 1}: {line}",
                fontsize=8,
            )
    doc.save(str(target))
    doc.close()
    return target


def _run(args: list[str], *, timeout: int = 180) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("DOREADER_LOG", None)
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(ENTRYPOINT), *args],
        capture_output=True,
        cwd=str(ROOT),
        env=env,
        timeout=timeout,
        check=False,
    )
    elapsed = time.perf_counter() - started
    stdout = proc.stdout.decode("utf-8", errors="replace")
    return {
        "code": proc.returncode,
        "elapsed_seconds": elapsed,
        "stdout": stdout,
        "stderr": proc.stderr.decode("utf-8", errors="replace"),
    }


def _timed(args: list[str], repeat: int = 1) -> tuple[list[float], list[dict[str, Any]]]:
    runs = [_run(args) for _ in range(repeat)]
    return [run["elapsed_seconds"] for run in runs], runs


def _summary(times: list[float]) -> dict[str, Any]:
    return {
        "runs": len(times),
        "times_seconds": [round(t, 4) for t in times],
        "median_seconds": round(statistics.median(times), 4),
        "min_seconds": round(min(times), 4),
        "max_seconds": round(max(times), 4),
    }


def run_benchmark(report_dir: Path) -> dict[str, Any]:
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="doreader-bench-") as tmp:
        tmp_path = Path(tmp)
        samples = tmp_path / "samples"
        generate_fixtures.generate_all(samples)

        # 1) inspect on representative fixtures (warm-up once, then 3 runs each)
        _run(["inspect", str(samples / "single.pdf"), "--format", "json"])
        inspect_cases: dict[str, Any] = {}
        worst_inspect = 0.0
        for name in ("single.pdf", "sample.pdf", "tables.pdf", "rich.docx", "rich.pdf"):
            times, runs = _timed(
                ["inspect", str(samples / name), "--format", "json"], repeat=3
            )
            assert all(run["code"] == 0 for run in runs), name
            stats = _summary(times)
            stats["stdout_chars"] = len(runs[-1]["stdout"])
            stats["estimated_tokens"] = len(runs[-1]["stdout"]) // 4
            inspect_cases[name] = stats
            worst_inspect = max(worst_inspect, stats["median_seconds"])

        # 2) 100-page PDF text extraction
        text_times, text_runs = _timed(
            ["text", str(samples / "big.pdf"), "--format", "json"], repeat=1
        )
        assert text_runs[0]["code"] == 0, text_runs[0]["stderr"]
        text_payload = json.loads(text_runs[0]["stdout"])
        text_data = text_payload["data"]
        pdf_100 = {
            **_summary(text_times),
            "pages": text_data["pages_total"],
            "chars": len(text_data["text"]),
        }

        # 3) ~1 MB DOCX read
        docx_1mb = _make_1mb_docx(samples, tmp_path / "satu-megabyte.docx")
        docx_size = docx_1mb.stat().st_size
        assert docx_size >= 950_000, docx_size
        docx_out = tmp_path / "docx-out"
        docx_times, docx_runs = _timed(
            ["read", str(docx_1mb), "--out", str(docx_out), "--format", "json"],
            repeat=1,
        )
        assert docx_runs[0]["code"] == 0, docx_runs[0]["stderr"]
        docx_read = {
            **_summary(docx_times),
            "file_size_bytes": docx_size,
            "content_chars": (docx_out / "content.md").stat().st_size,
        }

        # 4) batch of 50 small files, --jobs 4
        batch_dir = tmp_path / "batch-input"
        batch_dir.mkdir()
        for index in range(1, 51):
            if index % 2 == 0:
                source = samples / "single.pdf"
                suffix = ".pdf"
            else:
                source = samples / "minimal.docx"
                suffix = ".docx"
            shutil.copyfile(source, batch_dir / f"file-{index:02d}{suffix}")
        batch_out = tmp_path / "batch-out"
        batch_times, batch_runs = _timed(
            [
                "batch",
                str(batch_dir),
                "--out",
                str(batch_out),
                "--jobs",
                "4",
                "--tasks",
                "text,tables,metadata",
                "--format",
                "json",
            ],
            repeat=1,
        )
        assert batch_runs[0]["code"] == 0, batch_runs[0]["stderr"]
        batch_manifest = json.loads(
            (batch_out / "manifest.json").read_text(encoding="utf-8")
        )
        batch_50 = {
            **_summary(batch_times),
            "files": len(batch_manifest["files"]),
            "ok": batch_manifest["totals"]["ok"],
            "failed": batch_manifest["totals"]["failed"],
            "jobs": 4,
        }

        # 5) token efficiency (NFR-07)
        dense_pdf = _make_dense_pdf(tmp_path / "dense-90-pages.pdf")
        dense_out = tmp_path / "dense-read"
        dense_read = _run(
            [
                "read",
                str(dense_pdf),
                "--out",
                str(dense_out),
                "--format",
                "json",
            ]
        )
        assert dense_read["code"] == 0, dense_read["stderr"]
        dense_data = json.loads(dense_read["stdout"])["data"]
        dense_content_md = (dense_out / "content.md").read_text(encoding="utf-8")
        read_text = str(dense_data.get("text") or "")
        inspect_sample = inspect_cases["sample.pdf"]
        inspect_token_values = [
            stats["estimated_tokens"] for stats in inspect_cases.values()
        ]
        token_efficiency = {
            "inspect_estimated_tokens_max": max(inspect_token_values),
            "inspect_estimated_tokens_median": round(
                statistics.median(inspect_token_values), 1
            ),
            "inspect_stdout_chars_sample": inspect_sample["stdout_chars"],
            "read_dense_pdf_pages": dense_data["pages_total"],
            "read_dense_pdf_chars_total": dense_data["chars_total"],
            "read_default_chars_returned": dense_data["chars_returned"],
            "read_default_text_chars_with_marker": len(read_text),
            "read_default_truncated": dense_data["truncated"],
            "read_truncation_marker_present": "[... terpotong:" in read_text,
            "read_content_md_chars_on_disk": len(dense_content_md),
            "token_estimate_method": "chars / 4 heuristic over JSON stdout",
        }

    checks = {
        "inspect_under_1s": worst_inspect < TARGETS["inspect_seconds"],
        "pdf_100_pages_text_under_10s": pdf_100["median_seconds"]
        < TARGETS["pdf_100_pages_text_seconds"],
        "docx_1mb_read_under_3s": docx_read["median_seconds"]
        < TARGETS["docx_1mb_read_seconds"],
        "batch_50_files_jobs4_under_60s": batch_50["median_seconds"]
        <= TARGETS["batch_50_files_jobs4_seconds"],
        "inspect_tokens_within_budget": token_efficiency["inspect_estimated_tokens_max"]
        <= TARGETS["inspect_estimated_tokens_max"],
        "read_default_capped_at_40000_chars": (
            token_efficiency["read_default_chars_returned"]
            <= TARGETS["read_default_chars"]
            and token_efficiency["read_default_truncated"] is True
            and token_efficiency["read_truncation_marker_present"] is True
        ),
    }

    report = {
        "schema_version": "1.0",
        "epic": "E9",
        "description": "NFR-02 performance & NFR-07 token efficiency benchmark (outside OCR).",
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
        },
        "targets": TARGETS,
        "inspect": inspect_cases,
        "pdf_100_pages_text": pdf_100,
        "docx_1mb_read": docx_read,
        "batch_50_files_jobs4": batch_50,
        "token_efficiency": token_efficiency,
        "checks": checks,
        "all_checks_passed": all(checks.values()),
    }

    (report_dir / "benchmark.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (report_dir / "benchmark.md").write_text(_render_markdown(report), encoding="utf-8")
    return report


def _render_markdown(report: dict[str, Any]) -> str:
    inspect = report["inspect"]
    pdf = report["pdf_100_pages_text"]
    docx = report["docx_1mb_read"]
    batch = report["batch_50_files_jobs4"]
    tokens = report["token_efficiency"]
    checks = report["checks"]
    def status(key: str) -> str:
        return "PASS" if checks[key] else "FAIL"

    worst_inspect = max(s["median_seconds"] for s in inspect.values())
    tokens_summary = (
        f"{tokens['inspect_estimated_tokens_median']:.0f} / "
        f"{tokens['inspect_estimated_tokens_max']} token"
    )
    read_summary = (
        f"{tokens['read_default_chars_returned']:,} karakter dikembalikan + penanda "
        f"(truncated={tokens['read_default_truncated']})"
    )
    lines = [
        "# Laporan Benchmark — E9",
        "",
        report["description"],
        "",
        "## Lingkungan",
        "",
        f"- Python {report['environment']['python']} ({report['environment']['platform']})",
        f"- CPU count: {report['environment']['cpu_count']}",
        "",
        "## Ringkasan",
        "",
        "| Metrik | Hasil | Target | Status |",
        "|---|---|---|---|",
        f"| `inspect` (median terburuk dari 5 fixture) | {worst_inspect:.3f} dtk "
        f"| < 1 dtk | {status('inspect_under_1s')} |",
        f"| Teks PDF 100 halaman (`big.pdf`, {pdf['pages']} hlm) "
        f"| {pdf['median_seconds']:.3f} dtk | < 10 dtk "
        f"| {status('pdf_100_pages_text_under_10s')} |",
        f"| `read` DOCX {docx['file_size_bytes']:,} byte "
        f"| {docx['median_seconds']:.3f} dtk | < 3 dtk "
        f"| {status('docx_1mb_read_under_3s')} |",
        f"| Batch {batch['files']} file kecil (`--jobs 4`) "
        f"| {batch['median_seconds']:.3f} dtk | <= 60 dtk "
        f"| {status('batch_50_files_jobs4_under_60s')} |",
        f"| Token `inspect` (estimasi chars/4, median/maks) | {tokens_summary} "
        f"| <= ~400 token (toleransi 10%) "
        f"| {status('inspect_tokens_within_budget')} |",
        f"| `read` default PDF padat ({tokens['read_dense_pdf_chars_total']:,} karakter) "
        f"| {read_summary} | <= 40.000 karakter "
        f"| {status('read_default_capped_at_40000_chars')} |",
        "",
        f"Semua target lulus: **{'YA' if report['all_checks_passed'] else 'TIDAK'}**",
        "",
        "## Detail `inspect`",
        "",
        "| Fixture | Median (dtk) | Min (dtk) | Max (dtk) | stdout chars | Estimasi token |",
        "|---|---|---|---|---|---|",
    ]
    for name, stats in inspect.items():
        lines.append(
            f"| {name} | {stats['median_seconds']:.3f} | {stats['min_seconds']:.3f} | "
            f"{stats['max_seconds']:.3f} | {stats['stdout_chars']} | {stats['estimated_tokens']} |"
        )
    lines += [
        "",
        "## Detail workload",
        "",
        f"- Teks PDF 100 halaman: {pdf['chars']} karakter dari {pdf['pages']} halaman, "
        f"median {pdf['median_seconds']:.3f} dtk.",
        f"- DOCX ~1 MB: ukuran {docx['file_size_bytes']:,} byte, `content.md` "
        f"{docx['content_chars']:,} karakter, median {docx['median_seconds']:.3f} dtk.",
        f"- Batch 50 file: {batch['ok']} sukses, {batch['failed']} gagal, median "
        f"{batch['median_seconds']:.3f} dtk dengan `--jobs 4`.",
        f"- `read` default atas PDF padat ({tokens['read_dense_pdf_pages']} halaman, "
        f"{tokens['read_dense_pdf_chars_total']:,} karakter): mengembalikan "
        f"{tokens['read_default_chars_returned']:,} karakter dengan penanda terpotong; "
        "`content.md` di disk menyimpan "
        f"{tokens['read_content_md_chars_on_disk']:,} karakter penuh.",
        "- Estimasi token memakai heuristik `panjang_karakter / 4` atas stdout JSON `inspect`.",
        "",
        "Di luar cakupan benchmark: OCR (target terpisah ± 2–6 dtk/halaman CPU).",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report-dir",
        default=str(HERE / "reports"),
        help="Folder laporan (default: tests/evals/reports)",
    )
    args = parser.parse_args(argv)
    report = run_benchmark(Path(args.report_dir))
    print(json.dumps({"checks": report["checks"], "passed": report["all_checks_passed"]}, indent=2))
    return 0 if report["all_checks_passed"] else 1


if __name__ == "__main__":  # pragma: no cover - CLI runner
    raise SystemExit(main())
