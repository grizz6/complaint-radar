"""Shared pieces of the acquisition loop (KICKOFF.md, Section 6)."""

from __future__ import annotations

import json
import logging
import zipfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from rich.progress import BarColumn, DownloadColumn, Progress, TransferSpeedColumn

from complaint_radar.config import ACCESS_LOG_PATH
from complaint_radar.http_client import (
    DownloadResult,
    PoliteClient,
    UnexpectedContentError,
    sha256_file,
)
from complaint_radar.manifest import ProvenanceRecord, append_record, utc_now

log = logging.getLogger(__name__)

MAX_ATTEMPTS_PER_METHOD = 3
Method = Callable[[], list[ProvenanceRecord]]


class SourceBlockedError(RuntimeError):
    """Every acquisition method for a source failed."""


class MethodUnavailableError(RuntimeError):
    """A method cannot work right now (missing key, manual step, firewall). Do not retry it."""


def run_methods(source_id: str, methods: list[tuple[str, Method]]) -> list[ProvenanceRecord]:
    """Try each method in order, up to 3 attempts each, and record provenance on success.

    If every method fails, the source is marked BLOCKED in the access log and an error is raised.
    """
    errors: list[str] = []
    for name, method in methods:
        for attempt in range(1, MAX_ATTEMPTS_PER_METHOD + 1):
            try:
                records = method()
            except (MethodUnavailableError, UnexpectedContentError) as exc:
                msg = f"{name}: {type(exc).__name__}: {exc}"
                log.warning(msg)
                errors.append(msg)
                break
            except Exception as exc:  # diagnose, then retry or fall through to the next method
                msg = f"{name} attempt {attempt}: {type(exc).__name__}: {exc}"
                log.warning(msg)
                errors.append(msg)
                continue
            for record in records:
                append_record(record)
            log.info("%s: OK via %s (%d file(s))", source_id, name, len(records))
            return records
    note = " ".join("; ".join(errors).split())[:1500]  # one line, so the table stays valid
    with ACCESS_LOG_PATH.open("a") as fh:
        fh.write(f"| {utc_now()} | {source_id} | BLOCKED | | | | | | {note} |\n")
    raise SourceBlockedError(f"{source_id} is BLOCKED: {note}")


def find_links(html: str, base_url: str, predicate: Callable[[str, str], bool]) -> list[str]:
    """Return absolute hrefs whose (href, link text) satisfy predicate, in page order."""
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"])
        text = " ".join(a.get_text(" ").split())
        if predicate(href, text) and href not in links:
            links.append(href)
    return links


def _meta_path(dest: Path) -> Path:
    return dest.with_name(dest.name + ".meta.json")


def download_with_progress(
    client: PoliteClient, url: str, dest: Path, expected_sha256: str | None = None
) -> DownloadResult:
    """Download with a progress bar, skipping the transfer when the local copy is current.

    A sidecar file (dest + .meta.json) stores the server's ETag, Last-Modified, size and our
    SHA256. If the server still reports the same ETag and size, and the local file still hashes
    to the stored SHA256, the download is skipped.
    """
    remote = client.head(url)
    etag = remote.headers.get("ETag")
    modified = remote.headers.get("Last-Modified")
    size = remote.headers.get("Content-Length")
    meta_path = _meta_path(dest)
    if dest.exists() and expected_sha256 is None and meta_path.exists():
        meta = json.loads(meta_path.read_text())
        current = (meta.get("etag"), str(meta.get("bytes"))) == (etag, size)
        if current and sha256_file(dest) == meta.get("sha256"):
            expected_sha256 = meta["sha256"]
    with Progress(
        "[progress.description]{task.description}",
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        transient=True,
    ) as bar:
        task = bar.add_task(dest.name, total=None)

        def update(done: int, total: int | None) -> None:
            bar.update(task, completed=done, total=total)

        result = client.download(url, dest, expected_sha256=expected_sha256, progress=update)
    meta_path.write_text(
        json.dumps(
            {
                "url": url,
                "final_url": result.final_url,
                "etag": etag,
                "last_modified": modified,
                "bytes": result.bytes,
                "sha256": result.sha256,
            },
            indent=2,
        )
    )
    return result


def extract_zip(zip_path: Path, out_dir: Path) -> list[Path]:
    """Extract every member of a ZIP safely (no paths outside out_dir) and return the files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            target = (out_dir / Path(info.filename).name).resolve()
            if out_dir.resolve() not in target.parents:
                raise ValueError(f"Unsafe path in ZIP: {info.filename}")
            if not (target.exists() and target.stat().st_size == info.file_size):
                with zf.open(info) as src, target.open("wb") as dst:
                    while block := src.read(1024 * 1024):
                        dst.write(block)
            extracted.append(target)
    return extracted
