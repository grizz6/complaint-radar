"""Polite HTTP client: rate limiting, retries with backoff, resumable streaming downloads."""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
)

from complaint_radar.config import USER_AGENT

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}
BACKOFF_SECONDS = (2, 4, 8)
CHUNK_SIZE = 1024 * 1024


class UnexpectedContentError(Exception):
    """The server answered 200 but with an HTML page instead of the expected file."""


class RetryableHTTPError(Exception):
    """A response that should be retried (429 or 5xx)."""

    def __init__(self, response: httpx.Response) -> None:
        super().__init__(f"HTTP {response.status_code} for {response.request.url}")
        self.response = response


def retry_after_seconds(response: httpx.Response) -> float | None:
    """Parse a Retry-After header given either as seconds or as an HTTP date."""
    value = response.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, when.timestamp() - time.time())


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, RetryableHTTPError | httpx.TransportError)


def _wait(state: RetryCallState) -> float:
    """Exponential backoff of 2, 4, 8 seconds, or the server's Retry-After if longer."""
    base = BACKOFF_SECONDS[min(state.attempt_number - 1, len(BACKOFF_SECONDS) - 1)]
    exc = state.outcome.exception() if state.outcome else None
    if isinstance(exc, RetryableHTTPError):
        hinted = retry_after_seconds(exc.response)
        if hinted is not None:
            return max(base, min(hinted, 300.0))
    return float(base)


def _log_retry(state: RetryCallState) -> None:
    exc = state.outcome.exception() if state.outcome else None
    log.warning("Attempt %d failed (%s); retrying", state.attempt_number, exc)


@dataclass
class DownloadResult:
    path: Path
    url: str
    final_url: str
    bytes: int
    sha256: str
    skipped: bool


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


class PoliteClient:
    """httpx wrapper that spaces requests out and retries transient failures."""

    def __init__(
        self,
        min_interval_s: float = 1.0,
        timeout_s: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(timeout_s, connect=20.0),
            follow_redirects=True,
            transport=transport,
        )
        self._min_interval_s = min_interval_s
        self._last_request = 0.0
        self._sleep = sleep

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self._min_interval_s:
            self._sleep(self._min_interval_s - elapsed)
        self._last_request = time.monotonic()

    def _retrying(self, func: Callable[..., Any]) -> Callable[..., Any]:
        return retry(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(3),
            wait=_wait,
            sleep=self._sleep,
            before_sleep=_log_retry,
            reraise=True,
        )(func)

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        """GET with throttling and retries. Raises for 4xx other than 429."""

        def _do() -> httpx.Response:
            self._throttle()
            response = self._client.get(url, **kwargs)
            if response.status_code in RETRY_STATUS:
                raise RetryableHTTPError(response)
            response.raise_for_status()
            return response

        return self._retrying(_do)()

    def head(self, url: str) -> httpx.Response:
        """HEAD request with throttling and retries; follows redirects."""

        def _do() -> httpx.Response:
            self._throttle()
            response = self._client.head(url)
            if response.status_code in RETRY_STATUS:
                raise RetryableHTTPError(response)
            response.raise_for_status()
            return response

        return self._retrying(_do)()

    def get_json(self, url: str, **kwargs: Any) -> Any:
        return self.get(url, **kwargs).json()

    def download(
        self,
        url: str,
        dest: Path,
        expected_sha256: str | None = None,
        progress: Callable[[int, int | None], None] | None = None,
        allow_html: bool = False,
    ) -> DownloadResult:
        """Stream url to dest, resuming a partial file with HTTP Range when possible.

        If dest exists and expected_sha256 matches, the download is skipped.
        """
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and expected_sha256 and sha256_file(dest) == expected_sha256:
            log.info("Skipping %s: checksum matches", dest.name)
            return DownloadResult(dest, url, url, dest.stat().st_size, expected_sha256, True)

        part = dest.with_name(dest.name + ".part")

        def _do() -> str:
            self._throttle()
            offset = part.stat().st_size if part.exists() else 0
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            with self._client.stream("GET", url, headers=headers) as response:
                if response.status_code in RETRY_STATUS:
                    raise RetryableHTTPError(response)
                if response.status_code == 416:
                    return str(response.url)  # partial file is already complete
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "")
                if not allow_html and content_type.startswith("text/html"):
                    body = response.read()[:500].decode("utf-8", "replace")
                    raise UnexpectedContentError(f"Got HTML instead of a file from {url}: {body}")
                if offset and response.status_code != 206:
                    log.info("Server ignored Range; restarting %s from zero", dest.name)
                    offset = 0
                length = response.headers.get("Content-Length")
                total = offset + int(length) if length else None
                done = offset
                with part.open("ab" if offset else "wb") as fh:
                    for chunk in response.iter_bytes(CHUNK_SIZE):
                        fh.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, total)
                if total is not None and done != total:
                    raise httpx.TransportError(f"Incomplete download: {done} of {total} bytes")
                return str(response.url)

        final_url = self._retrying(_do)()
        part.replace(dest)
        digest = sha256_file(dest)
        if expected_sha256 and digest != expected_sha256:
            raise ValueError(f"SHA256 mismatch for {dest.name}: {digest} != {expected_sha256}")
        return DownloadResult(dest, url, final_url, dest.stat().st_size, digest, False)
