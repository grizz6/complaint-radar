"""Daily refresh of the complaints table from the CFPB's full download file.

The CFPB republishes its whole database every morning. Complaints keep arriving for dates weeks in
the past, company responses settle after about 60 days, and a few complaints are withdrawn, so a
short "latest days" window would drift away from the source. This job reads the full file, compares
a fingerprint of every month with the previous run, and replaces only the months that changed.

Nothing is written until the new file passes every check, and the state file is saved last, so a
run that fails part way is repaired by the next one.
"""

from __future__ import annotations

import json
import logging
import os
import resource
import shutil
import tempfile
import time
import urllib.request
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Protocol

import duckdb

from complaint_radar.complaints_sql import snake_case, typed_select

log = logging.getLogger(__name__)

STATE_KEY = "state/complaints.json"
TABLE_PREFIX = "processed/complaints"
USER_AGENT = (
    "complaint-radar/0.1 (portfolio data project; https://github.com/grizz6/complaint-radar)"
)
COLUMNS = (
    "date_received",
    "product",
    "sub_product",
    "issue",
    "sub_issue",
    "company_public_response",
    "company",
    "state",
    "zip_code",
    "tags",
    "submitted_via",
    "date_sent_to_company",
    "company_response_to_consumer",
    "timely_response",
    "complaint_id",
)
MAX_SOURCE_AGE_DAYS = 4  # the file is rebuilt daily; allow for a long weekend
MAX_DATA_AGE_DAYS = 7
MIN_ROWS_VS_LAST_RUN = 0.99
ATTEMPTS = 3


class RefreshError(RuntimeError):
    """The new file failed a check. The published data was left as it was."""


class Store(Protocol):
    """Where the table and the state file live."""

    def read_json(self, key: str) -> dict[str, Any] | None: ...

    def write_json(self, key: str, value: dict[str, Any]) -> None: ...

    def upload(self, path: Path, key: str) -> None: ...


class S3Store:
    """Store backed by one S3 bucket."""

    def __init__(self, bucket: str) -> None:
        import boto3  # included in the AWS Lambda runtime

        self._bucket = bucket
        self._s3 = boto3.client("s3")

    def read_json(self, key: str) -> dict[str, Any] | None:
        try:
            body = self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        except self._s3.exceptions.NoSuchKey:
            return None
        return json.loads(body)

    def write_json(self, key: str, value: dict[str, Any]) -> None:
        self._s3.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=json.dumps(value, indent=1).encode(),
            ContentType="application/json",
        )

    def upload(self, path: Path, key: str) -> None:
        self._s3.upload_file(str(path), self._bucket, key)


def _request(url: str, method: str = "GET") -> urllib.request.Request:
    return urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})


def _with_retries[T](what: str, action: Callable[[], T], wait_s: float) -> T:
    """Retry network problems (URLError, HTTPError, timeouts and resets are all OSError)."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return action()
        except OSError as exc:
            if attempt == ATTEMPTS:
                raise RefreshError(f"{what} failed {attempt} times: {exc}") from exc
            log.warning("%s attempt %d failed: %s", what, attempt, exc)
            time.sleep(wait_s * attempt)
    raise AssertionError("unreachable")


def source_version(url: str, now: datetime, wait_s: float) -> dict[str, Any]:
    """ETag, date and size of the published file. Fails if the file has stopped updating."""

    def head() -> Any:
        with urllib.request.urlopen(_request(url, "HEAD"), timeout=60) as response:
            return response.headers

    headers = _with_retries("Checking the CFPB file", head, wait_s)
    modified = parsedate_to_datetime(headers["Last-Modified"])
    age_days = (now - modified).total_seconds() / 86400
    if age_days > MAX_SOURCE_AGE_DAYS:
        raise RefreshError(
            f"The CFPB file was last updated on {modified:%Y-%m-%d}, {age_days:.1f} days ago"
        )
    return {
        "etag": headers["ETag"],
        "last_modified": modified.isoformat(),
        "bytes": int(headers["Content-Length"]),
    }


def download(url: str, dest: Path, expected_bytes: int, wait_s: float) -> None:
    """Stream the file to disk and confirm its size."""

    def fetch() -> None:
        with urllib.request.urlopen(_request(url), timeout=120) as r, dest.open("wb") as out:
            shutil.copyfileobj(r, out, 1 << 20)
        size = dest.stat().st_size
        if size != expected_bytes:
            raise OSError(f"got {size:,} of {expected_bytes:,} bytes")

    _with_retries("Downloading the CFPB file", fetch, wait_s)


def unzip_single_csv(zip_path: Path, dest: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if len(names) != 1:
            raise RefreshError(f"Expected one CSV in the ZIP, found {archive.namelist()}")
        with archive.open(names[0]) as src, dest.open("wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)


def connect(work_dir: Path, memory_limit: str, threads: int) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{memory_limit}'")
    con.execute(f"SET threads = {int(threads)}")
    con.execute(f"SET temp_directory = '{work_dir / 'duckdb_tmp'}'")
    con.execute("SET preserve_insertion_order = false")
    return con


def load_csv(con: duckdb.DuckDBPyConnection, csv_path: Path, parquet_path: Path) -> None:
    """Type the CSV once into a compact Parquet file and expose it as the view `complaints`."""
    source = f"read_csv('{csv_path}', all_varchar=true, header=true)"
    headers = [row[0] for row in con.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()]
    names = tuple(snake_case(h) for h in headers)
    if names != COLUMNS:
        raise RefreshError(f"The CFPB changed its columns. Expected {COLUMNS}, got {names}")
    con.execute(
        f"COPY (SELECT {typed_select(headers)} FROM {source}) TO '{parquet_path}' (FORMAT parquet)"
    )
    con.execute(
        "CREATE VIEW complaints AS SELECT *, year(date_received) AS year, "
        f"month(date_received) AS month FROM read_parquet('{parquet_path}')"
    )


def check_rows(
    con: duckdb.DuckDBPyConnection, previous_rows: int | None, today: datetime
) -> dict[str, Any]:
    """Refuse a file that is truncated, duplicated, stale or missing dates."""
    rows, ids, undated, first, last = con.execute(
        "SELECT count(*), count(DISTINCT complaint_id), count(*) - count(date_received), "
        "min(date_received), max(date_received) FROM complaints"
    ).fetchone()
    problems = []
    if rows == 0 or ids != rows:
        problems.append(f"{rows:,} rows but {ids:,} distinct complaint IDs")
    if undated:
        problems.append(f"{undated:,} rows without a valid received date")
    if previous_rows and rows < previous_rows * MIN_ROWS_VS_LAST_RUN:
        problems.append(f"only {rows:,} rows, down from {previous_rows:,}")
    if last and (today.date() - last).days > MAX_DATA_AGE_DAYS:
        problems.append(f"newest complaint is from {last}")
    if problems:
        raise RefreshError("New file rejected: " + "; ".join(problems))
    return {"rows": rows, "first_date": str(first), "last_date": str(last)}


def month_fingerprints(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    """Row count and an order-independent content hash for every month."""
    rows = con.execute(
        f"SELECT year, month, count(*), sum(hash({', '.join(COLUMNS)})::HUGEINT) "
        "FROM complaints GROUP BY 1, 2 ORDER BY 1, 2"
    ).fetchall()
    return {f"{y}-{m:02d}": {"rows": n, "hash": str(h)} for y, m, n, h in rows}


def publish_month(con: duckdb.DuckDBPyConnection, month: str, work_dir: Path, store: Store) -> None:
    """Write one month to a single Parquet file and replace the published copy in one request."""
    year, number = (int(part) for part in month.split("-"))
    path = work_dir / "month.parquet"
    con.execute(
        f"COPY (SELECT {', '.join(COLUMNS)} FROM complaints WHERE year = {year} AND month = "
        f"{number} ORDER BY company, date_received, complaint_id) TO '{path}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    store.upload(path, f"{TABLE_PREFIX}/year={year}/month={number}/data_0.parquet")
    path.unlink()


def refresh(
    url: str,
    store: Store,
    work_dir: Path,
    *,
    memory_limit: str = "2GB",
    threads: int = 2,
    retry_wait_s: float = 20.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Bring the published complaints table up to date. Returns a summary of what changed."""
    now = now or datetime.now(UTC)
    state = store.read_json(STATE_KEY) or {"months": {}, "rows": None, "source": {}}
    source = source_version(url, now, retry_wait_s)
    if source["etag"] == state["source"].get("etag"):
        log.info("The CFPB file has not changed since the last run")
        return {"status": "unchanged", "rows": state["rows"], "months_updated": []}

    zip_path, csv_path = work_dir / "complaints.zip", work_dir / "complaints.csv"
    download(url, zip_path, source["bytes"], retry_wait_s)
    unzip_single_csv(zip_path, csv_path)
    zip_path.unlink()
    con = connect(work_dir, memory_limit, threads)
    try:
        load_csv(con, csv_path, work_dir / "complaints.parquet")
        csv_path.unlink()
        totals = check_rows(con, state["rows"], now)
        months = month_fingerprints(con)
        missing = sorted(set(state["months"]) - set(months))
        if missing:
            raise RefreshError(f"New file rejected: months with no complaints {missing}")
        changed = [m for m, print_ in months.items() if state["months"].get(m) != print_]
        for month in changed:
            publish_month(con, month, work_dir, store)
    finally:
        con.close()

    summary = {
        "status": "updated",
        **totals,
        "rows_added": totals["rows"] - state["rows"] if state["rows"] else None,
        "months_updated": changed,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    store.write_json(STATE_KEY, {**summary, "source": source, "months": months})
    return summary


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entry point. Any exception marks the run as failed, which triggers the email."""
    logging.getLogger().setLevel(logging.INFO)
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        summary = refresh(
            os.environ["SOURCE_URL"],
            S3Store(os.environ["DATA_BUCKET"]),
            Path(tmp),
            memory_limit=os.environ["DUCKDB_MEMORY"],
        )
    # AWS's own "Max Memory Used" may include file cache, so log what the process itself needed.
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024  # kilobytes on Linux
    log.info("Process peak memory: %d MB. Summary: %s", peak_mb, json.dumps(summary))
    return summary
