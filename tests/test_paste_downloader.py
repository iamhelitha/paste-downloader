import base64
import json
import os
import sys
import zlib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import paste_downloader as pd  # noqa: E402


# ── helpers ──


def _b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = pd.BASE58_ALPHABET[r] + out
    return "1" * (len(raw) - len(raw.lstrip(b"\x00"))) + out


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b"", json_data=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body
        self._json = json_data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self._body), 4):
            yield self._body[i:i + 4]


def _make_paste(text: str, key: bytes):
    """Encrypt *text* the way PrivateBin v2 does; return the API JSON."""
    iv, salt, iters = os.urandom(16), os.urandom(8), 1000
    adata = [[base64.b64encode(iv).decode(), base64.b64encode(salt).decode(),
              iters, 256, 128, "aes", "gcm", "zlib"], "plaintext", 0, 0]
    dk = PBKDF2HMAC(algorithm=SHA256(), length=32, salt=salt,
                    iterations=iters).derive(key)
    comp = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    data = comp.compress(json.dumps({"paste": text}).encode()) + comp.flush()
    ad = json.dumps(adata, separators=(",", ":")).encode()
    ct = AESGCM(dk).encrypt(iv, data, ad)
    return {"status": 0, "adata": adata, "ct": base64.b64encode(ct).decode()}


# ── base58 / decryption ──


@pytest.mark.parametrize("raw", [b"", b"\x00\x00ab", os.urandom(32)])
def test_base58_roundtrip(raw):
    assert pd._base58_decode(_b58encode(raw)) == raw


def test_base58_rejects_bad_char():
    with pytest.raises(ValueError):
        pd._base58_decode("0OIl")


def test_decrypt_paste_roundtrip(monkeypatch):
    key = os.urandom(32)
    text = "Links:\nhttps://fuckingfast.co/abc#Game.part1.rar\n"
    payload = _make_paste(text, key)
    monkeypatch.setattr(pd.requests, "get",
                        lambda *a, **k: FakeResponse(json_data=payload))
    url = f"https://paste.example/?deadbeef#{_b58encode(key)}"
    assert pd.decrypt_paste(url) == text


def test_decrypt_paste_wrong_key(monkeypatch):
    payload = _make_paste("x", os.urandom(32))
    monkeypatch.setattr(pd.requests, "get",
                        lambda *a, **k: FakeResponse(json_data=payload))
    url = f"https://paste.example/?id#{_b58encode(os.urandom(32))}"
    with pytest.raises(ValueError, match="Decryption failed"):
        pd.decrypt_paste(url)


def test_decrypt_paste_needs_fragment():
    with pytest.raises(ValueError, match="Bad URL"):
        pd.decrypt_paste("https://paste.example/?id")


# ── link / filename helpers ──


def test_extract_links_dedupes_and_strips():
    text = ('see https://a.com/f1.rar, and "https://a.com/f1.rar" '
            "(https://b.com/x#y.zip) https://paste.example/?other")
    assert pd.extract_links(text, exclude_host="paste.example") == [
        "https://a.com/f1.rar", "https://b.com/x#y.zip",
    ]


@pytest.mark.parametrize("name,expected", [
    ("a%20b.rar", "a b.rar"),
    ("../../evil.exe", "evil.exe"),
    ('bad:na*me?.txt', "bad_na_me_.txt"),
    ("CON.txt", "_CON.txt"),
    ("  . ", "download"),
])
def test_safe_filename(name, expected):
    assert pd.safe_filename(name) == expected


@pytest.mark.parametrize("cd,expected", [
    ('attachment; filename="My File.rar"', "My File.rar"),
    ("attachment; filename=plain.rar", "plain.rar"),
    ("attachment; filename*=UTF-8''caf%C3%A9.rar", "café.rar"),
    ("inline", None),
])
def test_content_disposition(cd, expected):
    assert pd._name_from_content_disposition(cd) == expected


def test_filename_for_prefers_fragment():
    assert pd.filename_for("https://h.co/abc#Game.part01.rar") == "Game.part01.rar"
    assert pd.filename_for("https://h.co/dir/file.zip") == "file.zip"


def test_resolve_passthrough_and_www(monkeypatch):
    monkeypatch.setattr(pd, "_resolve_fuckingfast", lambda u: "direct")
    assert pd.resolve_download_url("https://other.com/f") == "https://other.com/f"
    assert pd.resolve_download_url("https://www.fuckingfast.co/x") == "direct"


# ── downloading ──


def _patch_get(monkeypatch, responses, seen_headers):
    def fake_get(url, headers=None, **kw):
        seen_headers.append(headers or {})
        return responses.pop(0)
    monkeypatch.setattr(pd.requests, "get", fake_get)


def test_download_fresh(tmp_path, monkeypatch):
    body = b"0123456789abcdef"
    seen = []
    _patch_get(monkeypatch, [FakeResponse(
        headers={"Content-Length": str(len(body))}, body=body)], seen)
    name, skipped = pd.download_file("https://h.co/f.bin", tmp_path, "f.bin")
    assert (name, skipped) == ("f.bin", False)
    assert (tmp_path / "f.bin").read_bytes() == body
    assert not (tmp_path / "f.bin.part").exists()
    assert "Range" not in seen[0]


def test_download_resumes_partial(tmp_path, monkeypatch):
    body = b"0123456789abcdef"
    (tmp_path / "f.bin.part").write_bytes(body[:6])
    seen = []
    _patch_get(monkeypatch, [FakeResponse(
        status=206,
        headers={"Content-Range": f"bytes 6-15/{len(body)}",
                 "Content-Length": "10"},
        body=body[6:])], seen)
    pd.download_file("https://h.co/f.bin", tmp_path, "f.bin")
    assert seen[0]["Range"] == "bytes=6-"
    assert (tmp_path / "f.bin").read_bytes() == body


def test_download_restarts_when_range_ignored(tmp_path, monkeypatch):
    body = b"0123456789"
    (tmp_path / "f.bin.part").write_bytes(b"garbage")
    _patch_get(monkeypatch, [FakeResponse(
        headers={"Content-Length": str(len(body))}, body=body)], [])
    pd.download_file("https://h.co/f.bin", tmp_path, "f.bin")
    assert (tmp_path / "f.bin").read_bytes() == body


def test_download_stop_keeps_part(tmp_path, monkeypatch):
    body = b"x" * 40
    _patch_get(monkeypatch, [FakeResponse(
        headers={"Content-Length": "40"}, body=body)], [])
    calls = iter([False, False, True])
    with pytest.raises(pd._Stopped):
        pd.download_file("https://h.co/f.bin", tmp_path, "f.bin",
                         should_stop=lambda: next(calls))
    assert (tmp_path / "f.bin.part").read_bytes() == b"x" * 8
    assert not (tmp_path / "f.bin").exists()


def test_download_truncated_keeps_part(tmp_path, monkeypatch):
    _patch_get(monkeypatch, [FakeResponse(
        headers={"Content-Length": "100"}, body=b"short")], [])
    with pytest.raises(RuntimeError, match="incomplete"):
        pd.download_file("https://h.co/f.bin", tmp_path, "f.bin")
    assert (tmp_path / "f.bin.part").read_bytes() == b"short"


def test_download_rejects_html(tmp_path, monkeypatch):
    _patch_get(monkeypatch, [FakeResponse(
        headers={"Content-Type": "text/html"}, body=b"<html>")], [])
    with pytest.raises(RuntimeError, match="web page"):
        pd.download_file("https://h.co/f.bin", tmp_path, "f.bin")
    assert not list(tmp_path.iterdir())


def test_download_uses_content_disposition_and_skips_existing(tmp_path, monkeypatch):
    (tmp_path / "Real.rar").write_bytes(b"done")
    _patch_get(monkeypatch, [FakeResponse(
        headers={"Content-Disposition": 'attachment; filename="Real.rar"'},
        body=b"new")], [])
    assert pd.download_file("https://h.co/x", tmp_path, "x") == ("Real.rar", True)
    assert (tmp_path / "Real.rar").read_bytes() == b"done"


def test_fmt_eta():
    assert pd._fmt_eta(65) == "1:05"
    assert pd._fmt_eta(3725) == "1:02:05"
