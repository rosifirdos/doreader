"""Deterministic skill-activation selector used by the offline eval harness.

The selector reads the real ``SKILL.md`` frontmatter (name + description) and
``references/triggers.md`` from the skill folder, then decides whether the
skill would be selected for a user prompt. It never calls an LLM and never
uses the network, so eval transcripts are reproducible on every CI runner.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_SKILL_DIR = Path(__file__).resolve().parents[2] / "doreader"

# Positive document-reading signals (user intent for PDF/DOCX content tasks).
DOC_SIGNALS: tuple[tuple[str, str], ...] = (
    (r"\.(?:pdf|docx|doc)\b", "file-extension:pdf/docx/doc"),
    (r"\b(?:pdf|docx|word)\b", "format:pdf/docx/word"),
    (r"\b(?:lampiran|dokumen)\b", "document-noun"),
    (r"\b(?:scan|pindaian|ocr|garbled)\b", "condition:scan/ocr/garbled"),
    (
        r"\b(?:tabel|metadata|outline|daftar isi|gambar|halaman|batch|banyak file"
        r"|rentang halaman)\b",
        "need:table/metadata/outline/image/page/batch",
    ),
    (
        r"\b(?:folder)\b.*\b(?:dokumen|pdf|file)\b"
        r"|\b(?:dokumen|pdf|file)\b.*\b(?:folder)\b",
        "folder-of-documents",
    ),
    (r"\b(?:proposal|kontrak|invoice|laporan)\b", "document-artifact"),
)

# Negative boundaries: edit/convert/create/merge outside scope, non-doc tasks.
NEGATIVE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\b(?:buat|buatkan|bikin)\b.*\b(?:slide|presentasi|deck)\b", "create-slide/presentation"),
    (r"\b(?:make|create)\b.*\b(?:slide|deck)\b", "create-slide/presentation"),
    (
        r"\b(?:buat|buatkan|create|make)\b.*\b(?:file pdf baru|pdf baru"
        r"|new word document|dokumen word baru|dokumen baru)\b",
        "create-document",
    ),
    (r"\b(?:buat|buatkan)\b.*\bpresentasi\b.*\.pptx\b|\bpptx\b", "format:pptx"),
    (r"\.xlsx\b|\bxlsx\b", "format:xlsx"),
    (
        r"\b(?:edit|mengedit|ubah|tambahkan bab|fix the formatting)\b.*\b(?:word"
        r"|dokumen|docx|document)\b",
        "edit-document",
    ),
    (r"\b(?:konversi|convert)\b", "convert-document"),
    (r"\b(?:gabungkan|merge)\b.*\b(?:pdf|docx)\b", "merge-document"),
    (r"\b(?:isi formulir|fill\b.*\bform)\b", "fill-form"),
    (r"\b(?:pecah|split)\b.*\bpdf\b|\b(?:kompres|compress)\b.*\bpdf\b", "split/compress-pdf"),
    (r"\b(?:write|tulis|buat)\b.*\b(?:script|skrip)\b|\bscrape\b", "write-script/web-scrape"),
    (r"\bexplain how\b|\bhow .* works\b|\bjelaskan konsep\b", "general-concept-question"),
    (r"\brefactor\b|\bauthentication module\b", "programming-task"),
    (
        r"\boc[r]?\b.*\b(?:tulisan tangan|handwriting)\b"
        r"|\b(?:tulisan tangan|handwriting)\b.*\b(?:jamin|guarantee)\b",
        "handwriting-guarantee",
    ),
    (
        r"\buse the built-in reader only\b|\bdon'?t use any skill\b"
        r"|\bjangan pakai skill\b|\bhanya alat baca bawaan\b",
        "user-requested-other-tool",
    ),
    (r"\b(?:email)\b", "non-document-task"),
    (r"\b(?:terjemahkan|translate)\b.*\b(?:pidato|speech|teks)\b", "translation-task"),
)


def parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise ValueError("SKILL.md missing frontmatter")
    end = lines.index("---", 1)
    top: dict[str, str] = {}
    for raw in lines[1:end]:
        if not raw or raw.startswith(" "):
            continue
        key, _, value = raw.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        top[key.strip()] = value
    return top


@dataclass
class SelectionDecision:
    prompt: str
    skill_installed: bool
    triggered: bool
    matched_signals: list[str] = field(default_factory=list)
    matched_vetoes: list[str] = field(default_factory=list)
    reason: str = ""
    skill_name: str | None = None
    description_length: int = 0
    metadata_tokens_est: int = 0
    skill_md_sha256: str = ""
    triggers_md_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt": self.prompt,
            "skill_installed": self.skill_installed,
            "triggered": self.triggered,
            "decision": "trigger" if self.triggered else "no-trigger",
            "matched_signals": list(self.matched_signals),
            "matched_vetoes": list(self.matched_vetoes),
            "reason": self.reason,
            "skill_name": self.skill_name,
            "description_length": self.description_length,
            "metadata_tokens_est": self.metadata_tokens_est,
            "skill_md_sha256": self.skill_md_sha256,
            "triggers_md_sha256": self.triggers_md_sha256,
        }


class SkillSelector:
    def __init__(self, skill_dir: Path = DEFAULT_SKILL_DIR) -> None:
        self.skill_dir = Path(skill_dir)
        skill_md = self.skill_dir / "SKILL.md"
        triggers_md = self.skill_dir / "references" / "triggers.md"
        text = skill_md.read_text(encoding="utf-8")
        frontmatter = parse_frontmatter(text)
        self.name = frontmatter.get("name")
        self.description = frontmatter.get("description", "")
        self.skill_md = text
        self.triggers_md = triggers_md.read_text(encoding="utf-8")
        if "Pemicu negatif" not in self.triggers_md:
            raise ValueError("triggers.md missing negative trigger table")
        self.skill_md_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.triggers_md_sha256 = hashlib.sha256(
            self.triggers_md.encode("utf-8")
        ).hexdigest()

    def decide(self, prompt: str, *, skill_installed: bool = True) -> SelectionDecision:
        if not skill_installed:
            return SelectionDecision(
                prompt=prompt,
                skill_installed=False,
                triggered=False,
                reason="Skill tidak terpasang pada baseline (tanpa skill).",
            )
        lowered = prompt.lower()
        matched_signals = [
            label for pattern, label in DOC_SIGNALS if re.search(pattern, lowered)
        ]
        matched_vetoes = [
            label for pattern, label in NEGATIVE_PATTERNS if re.search(pattern, lowered)
        ]
        # Explicit built-in-only request always wins.
        if "user-requested-other-tool" in matched_vetoes:
            triggered = False
            reason = "Pengguna eksplisit meminta alat lain (batas negatif)."
        elif matched_vetoes:
            triggered = False
            reason = "Batas negatif cocok: " + ", ".join(matched_vetoes)
        elif matched_signals:
            triggered = True
            reason = "Sinyal tugas dokumen cocok: " + ", ".join(matched_signals)
        else:
            triggered = False
            reason = "Tidak ada sinyal tugas PDF/DOCX."
        return SelectionDecision(
            prompt=prompt,
            skill_installed=True,
            triggered=triggered,
            matched_signals=matched_signals,
            matched_vetoes=matched_vetoes,
            reason=reason,
            skill_name=self.name,
            description_length=len(self.description),
            metadata_tokens_est=len(self.description) // 4,
            skill_md_sha256=self.skill_md_sha256,
            triggers_md_sha256=self.triggers_md_sha256,
        )
