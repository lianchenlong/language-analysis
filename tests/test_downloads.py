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
        return Response(206, b"second", {"Content-Length": "6", "Content-Range": "bytes 5-10/11"})
    monkeypatch.setattr(models.requests, "get", get)
    models.download_file("https://example.invalid/model", target, lambda *a: None, "model", expected)
    assert requests == [{"Accept-Encoding": "identity", "Range": "bytes=5-"}]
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


def test_complete_partial_is_reused_without_network(tmp_path, monkeypatch):
    target = tmp_path / "model.bin"
    target.with_suffix(".bin.part").write_bytes(b"complete")
    monkeypatch.setattr(models.requests, "get", lambda *a, **k: pytest.fail("Complete part should not use network"))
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


def test_gzip_length_is_not_compared_to_decoded_body(tmp_path, monkeypatch):
    target = tmp_path / "cmudict.dict"
    body = b"DECODED DICTIONARY\n" * 100
    calls = []
    def get(url, **kwargs):
        calls.append(kwargs["headers"])
        # iter_content returns decoded bytes even if the server ignores identity.
        return Response(200, body, {"Content-Length": "40", "Content-Encoding": "gzip"})
    monkeypatch.setattr(models.requests, "get", get)
    models.download_file("https://example.invalid/dict", target, lambda *a: None, "cmudict.dict",
                         hashlib.sha256(body).hexdigest())
    assert target.read_bytes() == body
    assert calls == [{"Accept-Encoding": "identity"}]


def test_gzip_response_still_requires_expected_hash(tmp_path, monkeypatch):
    target = tmp_path / "cmudict.dict"
    target.write_bytes(b"previous-good")
    monkeypatch.setattr(models.requests, "get", lambda *a, **k: Response(
        200, b"wrong", {"Content-Length": "10", "Content-Encoding": "gzip"}))
    with pytest.raises(ValueError, match="校验失败"):
        models.download_file("https://example.invalid/dict", target, lambda *a: None, "cmudict.dict", "0" * 64)
    assert target.read_bytes() == b"previous-good"


@pytest.mark.parametrize("response", [
    Response(416),
    Response(206, b"wrong offset", {"Content-Length": "12", "Content-Range": "bytes 1-12/20"}),
    Response(206, b"encoded range", {"Content-Encoding": "gzip", "Content-Range": "bytes 3-9/10"}),
])
def test_invalid_range_retries_from_start(tmp_path, monkeypatch, response):
    target = tmp_path / "model.bin"
    target.with_suffix(".bin.part").write_bytes(b"old")
    responses = iter((response, Response(200, b"complete", {"Content-Length": "8"})))
    calls = []
    def get(url, **kwargs):
        calls.append(kwargs["headers"])
        return next(responses)
    monkeypatch.setattr(models.requests, "get", get)
    models.download_file("https://example.invalid/model", target, lambda *a: None, "model",
                         hashlib.sha256(b"complete").hexdigest())
    assert target.read_bytes() == b"complete"
    assert calls == [{"Accept-Encoding": "identity", "Range": "bytes=3-"},
                     {"Accept-Encoding": "identity"}]
