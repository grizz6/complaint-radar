"""Source A, CFPB Consumer Complaint Database."""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

import duckdb

from complaint_radar.config import INTERIM_DIR, PROCESSED_DIR, RAW_DIR, REPO_ROOT, get_source
from complaint_radar.http_client import PoliteClient
from complaint_radar.ingest.common import (
    MethodUnavailableError,
    download_with_progress,
    extract_zip,
    find_links,
    run_methods,
)
from complaint_radar.manifest import ProvenanceRecord, schema_fingerprint

log = logging.getLogger(__name__)

SOURCE_ID = "cfpb_complaints"
RAW = RAW_DIR / SOURCE_ID
INTERIM = INTERIM_DIR / SOURCE_ID
PROCESSED = PROCESSED_DIR / SOURCE_ID
DATE_COLUMNS = ("date_received", "date_sent_to_company")


def snake_case(name: str) -> str:
    """Convert a CSV header to snake_case, e.g. 'Date received' becomes 'date_received'."""
    return re.sub(r"[^0-9a-z]+", "_", name.strip().lower()).strip("_")


def _method(name: str) -> dict:
    return next(m for m in get_source(SOURCE_ID)["methods"] if m["name"] == name)


def discover_bulk_url(client: PoliteClient) -> str:
    """Find the bulk CSV ZIP link on the landing page; warn if it differs from the expected URL."""
    method = _method("bulk_csv_zip")
    html = client.get(method["page_url"]).text
    wanted = method["link_text"].lower()
    links = find_links(html, method["page_url"], lambda href, text: wanted in text.lower())
    if not links:
        raise RuntimeError("Bulk CSV ZIP link not found on the landing page")
    if links[0] != method["expected_url"]:
        log.warning(
            "Landing page link %s differs from expected %s", links[0], method["expected_url"]
        )
    return links[0]


def csv_to_parquet(csv_path: Path, out_dir: Path) -> tuple[int, list[tuple[str, str]]]:
    """Convert the complaints CSV to Parquet partitioned by year and month of date received.

    Every column is read as text so ZIP codes and IDs keep their original form; dates and the
    complaint ID are then cast explicitly. Returns (row count, [(column, type)]).
    """
    if out_dir.exists():
        shutil.rmtree(out_dir)
    con = duckdb.connect()
    path_literal = str(csv_path).replace("'", "''")
    con.execute(
        f"CREATE VIEW src AS SELECT * FROM read_csv('{path_literal}', "
        "all_varchar=true, header=true)"
    )
    raw_cols = [row[0] for row in con.execute("DESCRIBE src").fetchall()]
    selects = []
    for col in raw_cols:
        new = snake_case(col)
        quoted = '"' + col.replace('"', '""') + '"'
        if new in DATE_COLUMNS:
            selects.append(f"TRY_CAST({quoted} AS DATE) AS {new}")
        elif new == "complaint_id":
            selects.append(f"CAST({quoted} AS BIGINT) AS {new}")
        else:
            selects.append(f"{quoted} AS {new}")
    con.execute(f"SET temp_directory = '{out_dir.parent / '.duckdb_tmp'}'")
    out_dir.mkdir(parents=True, exist_ok=True)
    con.execute(
        f"""
        COPY (
            SELECT {", ".join(selects)},
                   year(TRY_CAST("Date received" AS DATE)) AS year,
                   month(TRY_CAST("Date received" AS DATE)) AS month
            FROM src
        ) TO '{out_dir}' (FORMAT parquet, PARTITION_BY (year, month), COMPRESSION zstd)
        """
    )
    written = f"read_parquet('{out_dir}/**/*.parquet', hive_partitioning=true)"
    rows = con.execute(f"SELECT count(*) FROM {written}").fetchone()[0]
    schema = [(r[0], r[1]) for r in con.execute(f"DESCRIBE SELECT * FROM {written}").fetchall()]
    con.close()
    return rows, schema


def api_count(client: PoliteClient, start: str, end: str) -> int:
    """Total complaints the search API reports for an inclusive date_received window."""
    method = _method("search_api_by_month")
    params = {"date_received_min": start, "date_received_max": end, "size": 0, "no_aggs": "true"}
    data = client.get_json(method["url"], params=params)
    return int(data["hits"]["total"]["value"])


def bulk_method(client: PoliteClient) -> list[ProvenanceRecord]:
    url = discover_bulk_url(client)
    zip_path = RAW / "complaints.csv.zip"
    result = download_with_progress(client, url, zip_path)
    log.info("Downloaded %s (%s bytes)", zip_path.name, f"{result.bytes:,}")
    files = extract_zip(zip_path, INTERIM)
    csvs = [f for f in files if f.suffix.lower() == ".csv"]
    if len(csvs) != 1:
        raise RuntimeError(f"Expected one CSV in the ZIP, found {[f.name for f in files]}")
    rows, schema = csv_to_parquet(csvs[0], PROCESSED)
    log.info("Converted %s rows to Parquet in %s", f"{rows:,}", PROCESSED)
    return [
        ProvenanceRecord(
            source_id=SOURCE_ID,
            method="bulk_csv_zip",
            url=result.final_url,
            path=str(zip_path.relative_to(REPO_ROOT)),
            bytes=result.bytes,
            sha256=result.sha256,
            row_count=rows,
            column_count=len(schema) - 2,  # excludes the derived year and month partitions
            schema_fingerprint=schema_fingerprint(schema),
            notes=f"inner file {csvs[0].name} ({csvs[0].stat().st_size:,} bytes)"
            + ("; download skipped, checksum matched" if result.skipped else ""),
        )
    ]


def manual_method() -> list[ProvenanceRecord]:
    raise MethodUnavailableError(
        "Manual fallback: open https://www.consumerfinance.gov/data-research/consumer-complaints/, "
        "click 'Download all complaint data (CSV ZIP)', and save the file into "
        "data/inbox/cfpb_complaints/"
    )


def fetch() -> list[ProvenanceRecord]:
    with PoliteClient() as client:
        return run_methods(
            SOURCE_ID,
            [("bulk_csv_zip", lambda: bulk_method(client)), ("manual_download", manual_method)],
        )
