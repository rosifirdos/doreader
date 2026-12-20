"""Unit tests for text-layer classification and garbled-text heuristic (FR-10, FR-15)."""

from __future__ import annotations

from doreader.pdf.quality import (
    PageTextInfo,
    analyze_page,
    detect_garbled,
    overall_text_layer,
)


def test_normal_indonesian_text_is_not_garbled():
    text = (
        "Laporan tahunan ini merangkum anggaran, jadwal, dan risiko utama. "
        "Semua angka telah diverifikasi oleh tim keuangan."
    )
    result = detect_garbled(text)
    assert result.suspected is False
    assert result.valid_ratio == 1.0
    assert result.invalid_ratio == 0.0
    assert result.reasons == ()
    assert result.chars > 50


def test_normal_english_with_punctuation_is_not_garbled():
    text = (
        "The quick brown fox jumps over the lazy dog. "
        "Prices: 12.5%, 8.0%, and 3.75% (all inclusive); terms apply!"
    )
    result = detect_garbled(text)
    assert result.suspected is False


def test_mojibake_text_is_detected():
    text = "H\u00c3\u00a1lo mundo, informaci\u00c3\u00b3n p\u00c3\u00balica y \u00c3\u00a9xito."
    result = detect_garbled(text)
    assert result.suspected is True
    assert "mojibake" in result.reasons
    assert result.mojibake_hits >= 3
    assert result.valid_ratio > 0.8


def test_replacement_character_ratio_triggers_garbled():
    text = "\ufffd" * 20 + "abcdef"
    result = detect_garbled(text)
    assert result.suspected is True
    assert "invalid_chars" in result.reasons
    assert "replacement_char" in result.reasons
    assert result.invalid_ratio > 0.5
    assert result.valid_ratio < 0.5
    assert result.replacement_count == 20


def test_private_use_and_box_drawing_characters_count_as_invalid():
    text = ("\ue000" * 16) + "abcdefgh"
    result = detect_garbled(text)
    assert result.suspected is True
    assert "invalid_chars" in result.reasons

    boxed = ("\u2500" * 16) + "abcdefgh"
    boxed_result = detect_garbled(boxed)
    assert boxed_result.suspected is True
    assert "invalid_chars" in boxed_result.reasons


def test_long_tokens_without_spaces_trigger_garbled():
    token = "a" * 50
    text = " ".join([token] * 4)
    result = detect_garbled(text)
    assert result.suspected is True
    assert "long_tokens" in result.reasons
    assert result.long_token_ratio == 1.0
    assert result.avg_token_length == 50.0


def test_symbol_only_tokens_trigger_garbled():
    text = " ".join(["§§§", "¤¤¤", "©©©", "®®®", "¶¶¶", "±±±", "«««", "»»»"])
    result = detect_garbled(text)
    assert result.suspected is True
    assert "symbol_tokens" in result.reasons
    assert result.symbol_token_ratio == 1.0


def test_short_text_is_not_flagged():
    result = detect_garbled("\ufffd\ufffd\ufffd")
    assert result.suspected is False
    assert result.chars == 3


def test_empty_text_is_not_flagged():
    result = detect_garbled("")
    assert result.suspected is False
    assert result.chars == 0
    assert result.token_count == 0
    assert result.valid_ratio == 1.0
    assert result.to_dict()["suspected"] is False


def test_garbled_result_to_dict_has_all_diagnostics():
    data = detect_garbled("Halo dunia, ini teks normal untuk pengujian.").to_dict()
    assert set(data) == {
        "suspected",
        "valid_ratio",
        "invalid_ratio",
        "chars",
        "token_count",
        "avg_token_length",
        "long_token_ratio",
        "symbol_token_ratio",
        "mojibake_hits",
        "replacement_count",
        "reasons",
    }


class _FakeRect:
    width = 595.0
    height = 842.0


class _FakePage:
    def __init__(self, text: str = "", image_bbox: tuple[float, float, float, float] | None = None):
        self.rect = _FakeRect()
        self._text = text
        self._image_bbox = image_bbox

    def get_text(self, kind: str = "text") -> str:
        return self._text

    def get_image_info(self) -> list[dict]:
        if self._image_bbox is None:
            return []
        return [{"bbox": self._image_bbox}]


def test_analyze_page_none_when_no_text():
    info = analyze_page(_FakePage(""), 1)
    assert info.text_layer == "none"
    assert info.chars == 0
    assert info.to_dict() == {"page": 1, "text_layer": "none", "chars": 0}


def test_analyze_page_full_without_images():
    info = analyze_page(_FakePage("Halaman ini berisi teks yang cukup."), 2)
    assert info.text_layer == "full"
    assert info.chars > 0


def test_analyze_page_partial_when_large_image_with_little_text():
    page = _FakePage("Pindaian terbatas", image_bbox=(0.0, 0.0, 595.0, 842.0))
    info = analyze_page(page, 3)
    assert info.text_layer == "partial"
    assert info.has_large_image is True


def test_analyze_page_full_when_large_image_but_dense_text():
    dense = "kata " * 80  # 320 non-whitespace characters
    page = _FakePage(dense, image_bbox=(0.0, 0.0, 595.0, 842.0))
    info = analyze_page(page, 4)
    assert info.text_layer == "full"
    assert info.chars >= 300


def test_analyze_page_small_image_does_not_downgrade_to_partial():
    page = _FakePage("Teks biasa dengan gambar kecil.", image_bbox=(10.0, 10.0, 40.0, 40.0))
    info = analyze_page(page, 5)
    assert info.text_layer == "full"
    assert info.has_large_image is False


def test_overall_text_layer_aggregation():
    full = PageTextInfo(page=1, text_layer="full", chars=300)
    partial = PageTextInfo(page=2, text_layer="partial", chars=10)
    none = PageTextInfo(page=3, text_layer="none", chars=0)
    assert overall_text_layer([full, full]) == "full"
    assert overall_text_layer([none, none]) == "none"
    assert overall_text_layer([full, none]) == "partial"
    assert overall_text_layer([full, partial]) == "partial"
    assert overall_text_layer([]) == "none"
