"""The daily job, run against a tiny fake CFPB file served from this machine."""

import csv
import io
import json
import threading
import zipfile
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import duckdb
import pytest

from complaint_radar.pipeline.daily_refresh import STATE_KEY, RefreshError, refresh

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
HEADER = [
    "Date received",
    "Product",
    "Sub-product",
    "Issue",
    "Sub-issue",
    "Company public response",
    "Company",
    "State",
    "ZIP code",
    "Tags",
    "Submitted via",
    "Date sent to company",
    "Company response to consumer",
    "Timely response?",
    "Complaint ID",
]


def row(day: str, number: int, response: str = "In progress") -> list[str]:
    complaint = ["Mortgage", "", "Issue, with comma", "", ""]
    company = ['The "Big" Bank', "MO", "07001", ""]
    return [day, *complaint, *company, "Web", day, response, "Yes", str(number)]


BASE = [row("2026-10-05", 1), row("2026-11-20", 2), row("2026-12-09", 3), row("2026-12-10", 4)]


class FakeSite:
    """Serves one ZIP with the headers the real file has."""

    def __init__(self) -> None:
        self.modified, self.truncate, self.gets = NOW - timedelta(hours=2), 0, 0
        self.publish(BASE)
        site = self

        class Handler(BaseHTTPRequestHandler):
            def _headers(self) -> None:
                self.send_response(200)
                self.send_header("ETag", f'"{hash(site.body)}"')
                self.send_header("Last-Modified", format_datetime(site.modified, usegmt=True))
                self.send_header("Content-Length", str(len(site.body)))
                self.end_headers()

            def do_HEAD(self) -> None:
                self._headers()

            def do_GET(self) -> None:
                site.gets += 1
                self._headers()
                self.wfile.write(site.body[: len(site.body) - site.truncate])

            def log_message(self, *args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/complaints.csv.zip"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def publish(self, rows: list[list[str]], header: list[str] = HEADER) -> None:
        text = io.StringIO()
        csv.writer(text).writerows([header, *rows])
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("complaints.csv", text.getvalue())
        self.body = buffer.getvalue()


class FolderStore:
    """Stands in for the S3 bucket and records every write."""

    def __init__(self, root) -> None:
        self.root, self.writes = root, []

    def read_json(self, key):
        path = self.root / key
        return json.loads(path.read_text()) if path.exists() else None

    def write_json(self, key, value) -> None:
        self._write(key, json.dumps(value).encode())

    def upload(self, path, key) -> None:
        self._write(key, path.read_bytes())

    def _write(self, key, data) -> None:
        self.writes.append(key)
        (self.root / key).parent.mkdir(parents=True, exist_ok=True)
        (self.root / key).write_bytes(data)

    def table(self, sql: str):
        rel = (
            f"read_parquet('{self.root}/processed/complaints/**/*.parquet', hive_partitioning=true)"
        )
        return duckdb.sql(sql.format(t=rel)).fetchall()


@pytest.fixture
def site():
    fake = FakeSite()
    yield fake
    fake.server.shutdown()


@pytest.fixture
def run(site, tmp_path):
    store = FolderStore(tmp_path / "bucket")

    def _run():
        work = tmp_path / "work"
        work.mkdir(exist_ok=True)
        store.writes.clear()
        return refresh(site.url, store, work, now=NOW, retry_wait_s=0)

    _run.store = store
    return _run


def month_key(month: int) -> str:
    return f"processed/complaints/year=2026/month={month}/data_0.parquet"


def test_first_run_publishes_every_month_and_saves_state_last(run) -> None:
    summary = run()
    assert summary["rows"] == 4
    assert summary["months_updated"] == ["2026-10", "2026-11", "2026-12"]
    assert run.store.writes == [month_key(10), month_key(11), month_key(12), STATE_KEY]
    assert run.store.table("SELECT DISTINCT zip_code, company, sub_product FROM {t}") == [
        ("07001", 'The "Big" Bank', None)
    ]


def test_same_file_is_not_downloaded_or_written_again(run, site) -> None:
    run()
    assert run()["status"] == "unchanged"
    assert run.store.writes == []
    assert site.gets == 1


def test_only_changed_months_are_replaced(run, site) -> None:
    run()
    # A late complaint for October, a response update in December, and one withdrawal in December.
    site.publish([*BASE[:2], row("2026-10-31", 9), row("2026-12-09", 3, "Closed with explanation")])
    summary = run()
    assert summary["months_updated"] == ["2026-10", "2026-12"]
    assert month_key(11) not in run.store.writes
    assert run.store.table(
        "SELECT complaint_id, company_response_to_consumer FROM {t} ORDER BY 1"
    ) == [
        (1, "In progress"),
        (2, "In progress"),
        (3, "Closed with explanation"),
        (9, "In progress"),
    ]


def test_row_order_alone_is_not_a_change(run, site) -> None:
    run()
    site.publish(BASE[::-1])
    assert run()["months_updated"] == []


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (BASE[2:], "only 2 rows, down from 4"),
        ([*BASE, BASE[0]], "5 rows but 4 distinct"),
        ([*BASE, row("not a date", 8)], "1 rows without a valid received date"),
        (
            [BASE[0], BASE[1], row("2026-10-06", 5), row("2026-11-21", 6)],
            "newest complaint is from",
        ),
        ([*BASE[1:], row("2026-12-01", 7)], "months with no complaints"),
    ],
)
def test_bad_files_are_rejected_and_nothing_is_written(run, site, rows, message) -> None:
    run()
    site.publish(rows)
    with pytest.raises(RefreshError, match=message):
        run()
    assert run.store.writes == []


def test_renamed_column_is_rejected(run, site) -> None:
    site.publish(BASE, header=[*HEADER[:-1], "Case number"])
    with pytest.raises(RefreshError, match="changed its columns"):
        run()
    assert run.store.writes == []


def test_stale_source_is_reported(run, site) -> None:
    site.modified = NOW - timedelta(days=6)
    with pytest.raises(RefreshError, match=r"6\.0 days ago"):
        run()


def test_incomplete_download_is_retried_then_fails(run, site) -> None:
    site.truncate = 10
    with pytest.raises(RefreshError, match="failed 3 times"):
        run()
    assert site.gets == 3
    assert run.store.writes == []
