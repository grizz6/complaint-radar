import hashlib

import httpx
import pytest

from complaint_radar.http_client import (
    PoliteClient,
    UnexpectedContentError,
    retry_after_seconds,
)

BODY = b"complaint_id,company\n1,Bank\n" * 100


def make_client(handler) -> tuple[PoliteClient, list[float]]:
    sleeps: list[float] = []
    client = PoliteClient(
        min_interval_s=0, transport=httpx.MockTransport(handler), sleep=sleeps.append
    )
    return client, sleeps


def test_retry_after_parses_seconds() -> None:
    response = httpx.Response(429, headers={"Retry-After": "7"})
    assert retry_after_seconds(response) == 7.0


def test_get_retries_429_and_honors_retry_after() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        return httpx.Response(200, json={"ok": True})

    client, sleeps = make_client(handler)
    assert client.get_json("https://example.test/api") == {"ok": True}
    assert calls["n"] == 2
    assert sleeps == [5.0]


def test_get_gives_up_after_three_attempts() -> None:
    client, sleeps = make_client(lambda request: httpx.Response(503))
    with pytest.raises(Exception, match="503"):
        client.get("https://example.test/api")
    assert sleeps == [2.0, 4.0]


def test_get_does_not_retry_404() -> None:
    client, sleeps = make_client(lambda request: httpx.Response(404))
    with pytest.raises(httpx.HTTPStatusError):
        client.get("https://example.test/missing")
    assert sleeps == []


def test_download_resumes_with_range(tmp_path) -> None:
    dest = tmp_path / "file.csv"
    (tmp_path / "file.csv.part").write_bytes(BODY[:1000])

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Range"] == "bytes=1000-"
        rest = BODY[1000:]
        return httpx.Response(206, content=rest, headers={"Content-Length": str(len(rest))})

    client, _ = make_client(handler)
    result = client.download("https://example.test/file.csv", dest)
    assert dest.read_bytes() == BODY
    assert result.sha256 == hashlib.sha256(BODY).hexdigest()
    assert not result.skipped


def test_download_skips_when_checksum_matches(tmp_path) -> None:
    dest = tmp_path / "file.csv"
    dest.write_bytes(BODY)
    client, _ = make_client(lambda request: pytest.fail("should not request"))
    result = client.download(
        "https://example.test/file.csv", dest, expected_sha256=hashlib.sha256(BODY).hexdigest()
    )
    assert result.skipped


def test_download_rejects_html_error_page(tmp_path) -> None:
    page = b"<html><title>Request Rejected</title></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=page, headers={"Content-Type": "text/html"})

    client, _ = make_client(handler)
    with pytest.raises(UnexpectedContentError, match="Request Rejected"):
        client.download("https://example.test/data.csv", tmp_path / "data.csv")
    assert not (tmp_path / "data.csv").exists()
