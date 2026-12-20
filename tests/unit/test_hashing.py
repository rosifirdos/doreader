"""Unit tests for hashing helpers."""

from __future__ import annotations

import hashlib

import pytest
from doreader.util.hashing import sha256_bytes, sha256_file

KNOWN_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
KNOWN_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_sha256_bytes_known_vectors():
    assert sha256_bytes(b"") == KNOWN_EMPTY
    assert sha256_bytes(b"abc") == KNOWN_ABC


def test_sha256_file_matches_hashlib(tmp_path):
    path = tmp_path / "data.bin"
    payload = bytes(range(256)) * 1000
    path.write_bytes(payload)
    assert sha256_file(path) == hashlib.sha256(payload).hexdigest()


def test_sha256_file_small_chunks_give_same_digest(tmp_path):
    path = tmp_path / "data.bin"
    path.write_bytes(b"abcdefghij" * 100)
    assert sha256_file(path, chunk_size=7) == sha256_file(path)
    assert sha256_file(path) == hashlib.sha256(b"abcdefghij" * 100).hexdigest()


def test_sha256_file_empty(tmp_path):
    path = tmp_path / "empty.bin"
    path.write_bytes(b"")
    assert sha256_file(path) == KNOWN_EMPTY


def test_sha256_file_invalid_chunk_size(tmp_path):
    path = tmp_path / "x.bin"
    path.write_bytes(b"x")
    with pytest.raises(ValueError):
        sha256_file(path, chunk_size=0)
