"""Integration tests: ``doreader text`` for PDF (FR-11, FR-12, FR-13, FR-15, FR-18)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from doreader.util.unicode_norm import INVISIBLE_CHARS, LIGATURES, ODD_SPACES

PAGE_BLOCK_RE = re.compile(r"<!-- page: (\d+) -->\n?(.*?)<!-- /page -->", re.DOTALL)
TOKEN_RE = re.compile(r"[0-9A-Za-z_]+")
PASSWORD = "sandi-salah-sekali-999"


def page_blocks(text: str) -> dict[int, str]:
    return {int(match.group(1)): match.group(2) for match in PAGE_BLOCK_RE.finditer(text)}


def tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.casefold())


def token_recall(expected: str, actual: str) -> float:
    expected_tokens = tokens(expected)
    if not expected_tokens:
        return 1.0
    actual_set = set(tokens(actual))
    return sum(1 for token in expected_tokens if token in actual_set) / len(expected_tokens)


def test_text_single_page_fixture_markers_and_recall(cli, samples: Path, validate_envelope):
    result = cli("text", str(samples / "single.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "text"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    assert envelope["warnings"] == []
    assert envelope["source"]["format"] == "pdf"
    assert envelope["source"]["path"] == str((samples / "single.pdf").resolve())

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["mode"] == "layout"
    assert data["pages_total"] == 1
    assert data["pages"] == [1]
    assert data["truncated"] is False
    assert data["chars_total"] == len(data["text"])
    assert data["chars_returned"] == data["chars_total"]
    assert data["text"].startswith("<!-- page: 1 -->\n")
    assert data["text"].endswith("<!-- /page -->")
    assert data["text"].count("<!-- page: 1 -->") == 1
    assert data["text"].count("<!-- /page -->") == 1

    blocks = page_blocks(data["text"])
    assert list(blocks) == [1]
    expected = "Halaman 1: Laporan sintetis doreader. Tabel 1: Anggaran (juta rupiah)"
    assert token_recall(expected, blocks[1]) >= 0.99
    assert token_recall(expected, blocks[1]) == 1.0


def test_text_long_fixture_all_pages_marked_and_recall(cli, samples: Path, validate_envelope):
    result = cli("text", str(samples / "long.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["pages_total"] == 20
    assert data["pages"] == list(range(1, 21))
    assert data["truncated"] is False
    text = data["text"]
    assert text.count("<!-- page:") == 20
    assert text.count("<!-- /page -->") == 20
    blocks = page_blocks(text)
    assert list(blocks) == list(range(1, 21))

    all_expected_tokens: list[str] = []
    all_actual_tokens: list[str] = []
    for number in range(1, 21):
        expected = (
            f"Halaman {number}: Laporan sintetis doreader (kode H{number:03d}). "
            f"Tabel {number}: Anggaran (juta rupiah)"
        )
        assert token_recall(expected, blocks[number]) >= 0.99
        assert f"h{number:03d}" in tokens(blocks[number])
        all_expected_tokens.extend(tokens(expected))
        all_actual_tokens.extend(tokens(blocks[number]))
    actual_set = set(all_actual_tokens)
    recall = sum(1 for token in all_expected_tokens if token in actual_set) / len(
        all_expected_tokens
    )
    assert recall >= 0.99


def test_text_pages_selection_returns_only_requested_pages_in_order(
    cli, samples: Path, validate_envelope
):
    result = cli(
        "text", str(samples / "long.pdf"), "--pages", "2,5-6", "--format", "json"
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["pages_total"] == 20
    assert data["pages"] == [2, 5, 6]
    assert data["truncated"] is False
    blocks = page_blocks(data["text"])
    assert list(blocks) == [2, 5, 6]
    assert data["text"].count("<!-- page:") == 3
    assert data["text"].count("<!-- /page -->") == 3
    for number in (2, 5, 6):
        assert f"h{number:03d}" in tokens(blocks[number])
        assert f"h{number:03d}" in tokens(data["text"])
    for absent in ("h001", "h003", "h004", "h007", "h020"):
        assert absent not in tokens(data["text"])
    # Pages are emitted in the order requested, without duplicating repeated pages.
    reordered = cli(
        "text", str(samples / "long.pdf"), "--pages", "6,2", "--format", "json"
    ).json()
    assert reordered["data"]["pages"] == [6, 2]
    assert list(page_blocks(reordered["data"]["text"])) == [6, 2]

    deduped = cli(
        "text", str(samples / "long.pdf"), "--pages", "3,3,1-2", "--format", "json"
    ).json()
    assert deduped["data"]["pages"] == [3, 1, 2]
    assert list(page_blocks(deduped["data"]["text"])) == [3, 1, 2]


@pytest.mark.parametrize("spec", ["0", "3-1", "99", "1,,2", "abc", ""])
def test_text_invalid_pages_spec_is_usage_error(cli, samples: Path, validate_envelope, spec):
    result = cli(
        "text", str(samples / "sample.pdf"), "--pages", spec, "--format", "json"
    )
    assert result.code == 2
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "text"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 2
    assert envelope["error"]["message"]
    assert envelope["error"]["hint"]


@pytest.mark.parametrize("mode", ["plain", "blocks", "layout"])
def test_text_modes_and_multicolumn_reading_order(
    cli, samples: Path, validate_envelope, mode
):
    result = cli(
        "text",
        str(samples / "two-column.pdf"),
        "--mode",
        mode,
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["mode"] == mode
    assert data["pages"] == [1]
    assert envelope["warnings"] == []
    text = data["text"]
    labels = [
        "Header Laporan",
        "KIRI-1:",
        "KIRI-2:",
        "KIRI-3:",
        "KIRI-4:",
        "KIRI-5:",
        "KIRI-6:",
        "KANAN-1:",
        "KANAN-2:",
        "KANAN-3:",
        "KANAN-4:",
        "KANAN-5:",
        "KANAN-6:",
        "Footer dokumen",
    ]
    positions = [text.find(label) for label in labels]
    assert all(position != -1 for position in positions), positions
    assert positions == sorted(positions), positions
    assert text.find("KANAN-1:") > text.find("KIRI-6:")
    if mode == "plain":
        assert "KIRI-1: isi kolom kiri baris 1. KIRI-2:" in text
        assert "KANAN-1: isi kolom kanan baris 1. KANAN-2:" in text
    else:
        assert "KIRI-1: isi kolom kiri baris 1.\nKIRI-2:" in text
        assert "KANAN-1: isi kolom kanan baris 1.\nKANAN-2:" in text
    if mode == "layout":
        assert "KIRI-6: isi kolom kiri baris 6." in text


def test_text_default_mode_is_layout(cli, samples: Path):
    result = cli("text", str(samples / "sample.pdf"), "--format", "json")
    assert result.code == 0
    assert result.json()["data"]["mode"] == "layout"


def test_text_invalid_mode_is_usage_error(cli, samples: Path, validate_envelope):
    result = cli(
        "text", str(samples / "sample.pdf"), "--mode", "ngawur", "--format", "json"
    )
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 2


def test_text_unicode_fixture_odd_spaces_normalised(cli, samples: Path, validate_envelope):
    result = cli("text", str(samples / "unicode.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    text = envelope["data"]["text"]
    assert "Kata dengan spasi tak biasa." in text
    for char in ODD_SPACES:
        assert char not in text
    assert envelope["warnings"] == []


def test_text_unicode_fixture_ligatures_expanded(cli, samples: Path, validate_envelope):
    if not (samples / "unicode-ligatures.flag").exists():
        pytest.skip("Tidak ada font TrueType Unicode sistem untuk fixture ligatur")
    result = cli("text", str(samples / "unicode.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    text = envelope["data"]["text"]
    assert "Berkas file dan flow office (ligatur)." in text
    for char in [*LIGATURES, *INVISIBLE_CHARS, *ODD_SPACES]:
        assert char not in text
    assert "\ufffd" not in text


def test_text_max_chars_truncation_marker_and_continuation(
    cli, samples: Path, validate_envelope
):
    full = cli("text", str(samples / "long.pdf"), "--format", "json").json()["data"]["text"]
    result = cli(
        "text", str(samples / "long.pdf"), "--max-chars", "300", "--format", "json"
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["truncated"] is True
    assert data["chars_total"] == len(full)
    assert data["chars_returned"] == 300
    assert data["text"].startswith(full[:300])
    assert "[... terpotong: menampilkan 300 dari" in data["text"]
    assert "--pages" in data["text"]
    assert any("terpotong" in warning.lower() for warning in envelope["warnings"])
    assert envelope["next"]
    assert "doreader text" in envelope["next"][0]
    assert "--pages" in envelope["next"][0]
    assert "--pages 3-20" in envelope["next"][0]
    assert envelope["error"] is None

    # Cut before the first page ends: continuation starts again at page 1.
    early = cli(
        "text", str(samples / "long.pdf"), "--max-chars", "100", "--format", "json"
    ).json()
    assert early["data"]["truncated"] is True
    assert "--pages 1-20" in early["next"][0]


def test_text_within_max_chars_is_not_truncated(cli, samples: Path, validate_envelope):
    result = cli(
        "text", str(samples / "long.pdf"), "--max-chars", "40000", "--format", "json"
    )
    assert result.code == 0
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["truncated"] is False
    assert data["chars_returned"] == data["chars_total"]
    assert "[... terpotong" not in data["text"]
    assert envelope["next"] == []
    assert envelope["warnings"] == []


@pytest.mark.parametrize("bad", ["0", "-5"])
def test_text_invalid_max_chars_is_usage_error(cli, samples: Path, validate_envelope, bad):
    result = cli(
        "text", str(samples / "sample.pdf"), "--max-chars", bad, "--format", "json"
    )
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 2
    assert "--max-chars" in envelope["error"]["message"]
    assert envelope["error"]["hint"]


def test_text_garbled_warning_suggests_ocr(cli, samples: Path, validate_envelope):
    result = cli("text", str(samples / "garbled.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    warning_text = " ".join(envelope["warnings"]).lower()
    assert "garbled" in warning_text
    assert "ocr" in warning_text
    assert "H\u00c3\u00a1lo" in envelope["data"]["text"]

    markdown = cli("text", str(samples / "garbled.pdf"))
    assert markdown.code == 0
    lowered = markdown.stdout.lower()
    assert "garbled" in lowered
    assert "ocr" in lowered
    assert "Peringatan:" in markdown.stdout


def test_text_empty_page_marker_and_warning(cli, samples: Path, validate_envelope):
    result = cli("text", str(samples / "mixed.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    blocks = page_blocks(envelope["data"]["text"])
    assert list(blocks) == [1, 2, 3]
    assert blocks[2].strip() == ""
    assert "Pindaian terbatas" in blocks[3]
    assert any(
        "Halaman 2" in w and "tidak memiliki lapisan teks" in w for w in envelope["warnings"]
    )
    assert any("OCR" in w for w in envelope["warnings"])


def test_text_light_corrupt_pdf_is_repaired(cli, samples: Path, validate_envelope):
    result = cli("text", str(samples / "light-corrupt.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("dipulihkan otomatis" in warning for warning in envelope["warnings"])
    data = envelope["data"]
    assert data["pages_total"] == 3
    blocks = page_blocks(data["text"])
    assert list(blocks) == [1, 2, 3]
    for number in (1, 2, 3):
        assert f"Halaman {number}: laporan sintetis untuk uji perbaikan." in blocks[number]
        assert "Baris kedua berisi teks yang harus tetap terbaca." in blocks[number]
    markdown = cli("text", str(samples / "light-corrupt.pdf"))
    assert markdown.code == 0
    assert "dipulihkan otomatis" in markdown.stdout


def test_text_total_corrupt_pdf_returns_structured_exit_3(
    cli, samples: Path, validate_envelope
):
    result = cli("text", str(samples / "corrupt.pdf"), "--format", "json")
    assert result.code == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "text"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert "rusak" in envelope["error"]["message"].lower()
    assert envelope["error"]["hint"]
    assert envelope["error"]["next"]
    assert envelope["source"]["format"] == "pdf"

    markdown = cli("text", str(samples / "corrupt.pdf"))
    assert markdown.code == 3
    assert markdown.stdout.startswith("doreader: ERROR (kode 3)")
    assert "Traceback" not in markdown.stderr


def test_text_encrypted_pdf_with_correct_password(cli, samples: Path, validate_envelope):
    result = cli(
        "text",
        str(samples / "encrypted.pdf"),
        "--password",
        "rahasia",
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["warnings"] == []
    blocks = page_blocks(envelope["data"]["text"])
    assert list(blocks) == [1, 2]
    assert "dokumen rahasia sintetis" in blocks[1]
    assert "dokumen rahasia sintetis" in blocks[2]


@pytest.mark.parametrize("command_args", [["text"], ["metadata"], ["outline"]])
def test_encrypted_pdf_without_password_returns_exit_3(
    cli, samples: Path, validate_envelope, command_args
):
    result = cli(*command_args, str(samples / "encrypted.pdf"), "--format", "json")
    assert result.code == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert "membutuhkan password" in envelope["error"]["message"].lower()
    assert "--password" in envelope["error"]["hint"]
    assert any("--password" in step for step in envelope["error"]["next"])


@pytest.mark.parametrize("command_args", [["text"], ["metadata"], ["outline"]])
def test_encrypted_pdf_with_wrong_password_returns_exit_3_and_hides_password(
    cli, samples: Path, validate_envelope, command_args
):
    result = cli(
        *command_args,
        str(samples / "encrypted.pdf"),
        "--password",
        PASSWORD,
        "--format",
        "json",
        env={"DOREADER_LOG": "DEBUG"},
    )
    assert result.code == 3
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 3
    assert "password pdf salah" in envelope["error"]["message"].lower()
    assert envelope["error"]["hint"]
    assert "--password" in envelope["error"]["hint"]
    assert any("--password" in step for step in envelope["error"]["next"])
    assert PASSWORD not in result.stdout
    assert PASSWORD not in result.stderr


@pytest.mark.parametrize("command_name", ["text", "metadata", "outline"])
def test_docx_commands_return_capability_exit_5(
    cli, samples: Path, validate_envelope, command_name
):
    result = cli(command_name, str(samples / "sample.docx"), "--format", "json")
    assert result.code == 5
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == command_name
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 5
    assert "belum diimplementasikan" in envelope["error"]["message"]
    assert envelope["error"]["hint"]
    assert envelope["error"]["next"]


@pytest.mark.parametrize("command_name", ["text", "metadata", "outline"])
def test_unsupported_input_returns_exit_3(cli, samples: Path, validate_envelope, command_name):
    result = cli(command_name, str(samples / "notes.txt"), "--format", "json")
    assert result.code == 3
    envelope = validate_envelope(result.json())
    assert envelope["command"] == command_name
    assert envelope["error"]["code"] == 3


@pytest.mark.parametrize("command_name", ["text", "metadata", "outline"])
def test_missing_file_returns_usage_exit_2(cli, tmp_path: Path, validate_envelope, command_name):
    result = cli(command_name, str(tmp_path / "tidak-ada.pdf"), "--format", "json")
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 2
    assert "tidak ditemukan" in envelope["error"]["message"].lower()


def test_text_output_is_deterministic(cli, samples: Path):
    first = cli("text", str(samples / "long.pdf"), "--format", "json")
    second = cli("text", str(samples / "long.pdf"), "--format", "json")
    assert first.code == second.code == 0
    assert first.stdout == second.stdout

    multi_first = cli(
        "text", str(samples / "two-column.pdf"), "--pages", "1", "--format", "json"
    )
    multi_second = cli(
        "text", str(samples / "two-column.pdf"), "--pages", "1", "--format", "json"
    )
    assert multi_first.stdout == multi_second.stdout


def test_text_markdown_output_contains_page_markers(cli, samples: Path):
    result = cli("text", str(samples / "single.pdf"))
    assert result.code == 0
    assert result.stderr == ""
    assert result.stdout.startswith("<!-- page: 1 -->\n")
    assert result.stdout.rstrip("\n").endswith("<!-- /page -->")
    assert "Halaman 1: Laporan sintetis doreader." in result.stdout
    assert "Langkah berikutnya:" not in result.stdout

    truncated = cli("text", str(samples / "long.pdf"), "--max-chars", "300")
    assert truncated.code == 0
    assert "[... terpotong: menampilkan 300 dari" in truncated.stdout
    assert "Langkah berikutnya:" in truncated.stdout
    assert "--pages" in truncated.stdout
