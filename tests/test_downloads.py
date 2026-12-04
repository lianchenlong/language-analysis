"""Download contracts with controlled HTTP, never contact a remote service."""
import hashlib

import pytest

from ptecoach import models


class Response:
    def __init__(self, status, body=b"", headers=None):
        self.status_code = status
        self.body = body
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(str(self.status_code))

    def iter_content(self, size):
        yield self.body


def test_resume_then_checksum_validation(tmp_path, monkeypatch):
    target = tmp_path / "model.bin"
    partial = target.with_suffix(".bin.part")
    partial.write_bytes(b"first")
    expected = hashlib.sha256(b"firstsecond").hexdigest()
    requests = []
    def get(url, **kwargs):
        requests.append(kwargs["headers"])
        return Response(206, b"second", {"Content-Length": "6"})
    monkeypatch.setattr(models.requests, "get", get)
    models.download_file("https://example.invalid/model", target, lambda *a: None, "model", expected)
    assert requests == [{"Range": "bytes=5-"}]
    assert target.read_bytes() == b"firstsecond" and not partial.exists()


def test_server_ignoring_range_restarts_download(tmp_path, monkeypatch):
    target = tmp_path / "model.bin"
    target.with_suffix(".bin.part").write_bytes(b"old")
    monkeypatch.setattr(models.requests, "get", lambda *a, **k: Response(200, b"new", {"Content-Length": "3"}))
    models.download_file("https://example.invalid/model", target, lambda *a: None, "model",
                         hashlib.sha256(b"new").hexdigest())
    assert target.read_bytes() == b"new"


def test_bad_hash_preserves_previous_completed_file(tmp_path, monkeypatch):
    target = tmp_path / "model.bin"
    target.write_bytes(b"previous-good")
    monkeypatch.setattr(models.requests, "get", lambda *a, **k: Response(200, b"bad", {"Content-Length": "3"}))
    with pytest.raises(ValueError, match="校验失败"):
        models.download_file("https://example.invalid/model", target, lambda *a: None, "model", "0" * 64)
    assert target.read_bytes() == b"previous-good"
    assert not target.with_suffix(".bin.part").exists()


def test_complete_partial_handles_range_error(tmp_path, monkeypatch):
    target = tmp_path / "model.bin"
    target.with_suffix(".bin.part").write_bytes(b"complete")
    monkeypatch.setattr(models.requests, "get", lambda *a, **k: Response(416))
    models.download_file("https://example.invalid/model", target, lambda *a: None, "model",
                         hashlib.sha256(b"complete").hexdigest())
    assert target.read_bytes() == b"complete"


def test_truncated_response_keeps_partial_for_retry(tmp_path, monkeypatch):
    target = tmp_path / "model.bin"
    monkeypatch.setattr(models.requests, "get", lambda *a, **k: Response(200, b"short", {"Content-Length": "20"}))
    with pytest.raises(ValueError, match="下载不完整"):
        models.download_file("https://example.invalid/model", target, lambda *a: None, "model")
    assert not target.exists()
    assert target.with_suffix(".bin.part").read_bytes() == b"short"
