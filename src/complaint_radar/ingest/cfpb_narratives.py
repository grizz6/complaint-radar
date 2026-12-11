"""Source B, CFPB complaint narratives archive (fixed exports, Dec 2011 to Aug 2026)."""

from __future__ import annotations

import logging
import re
import shutil
import zipfile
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

SOURCE_ID = "cfpb_narratives"
RAW = RAW_DIR / SOURCE_ID
INTERIM = INTERIM_DIR / SOURCE_ID
PROCESSED = PROCESSED_DIR / SOURCE_ID
OUTPUT = PROCESSED / "narratives.parquet"


def _method(name: str) -> dict:
    return next(m for m in get_source(SOURCE_ID)["methods"] if m["name"] == name)


def list_archive_links(client: PoliteClient) -> list[str]:
    method = _method("archive_page_links")
    html = client.get(method["page_url"]).text
    pattern = re.compile(method["link_pattern"], re.IGNORECASE)
    links = find_links(html, method["page_url"], lambda href, _text: bool(pattern.search(href)))
    expected = int(method["expected_link_count"])
    if len(links) != expected:
        log.warning("Found %d ZIP links, expected %d", len(links), expected)
    return links


def export_number(name: str) -> int:
    """'CCDB_Export_12_July_2025_through_August_2025.zip' -> 12."""
    match = re.search(r"CCDB_Export_(\d+)_", name)
    return int(match.group(1)) if match else 0


def inner_format(zip_path: Path) -> list[tuple[str, int, str]]:
    """(member name, uncompressed bytes, detected format) for each file in the ZIP."""
    out = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            with zf.open(info) as fh:
                head = fh.read(64).lstrip(b"\xef\xbb\xbf").lstrip()
            if head[:1] in (b"[", b"{"):
                kind = "json"
            elif info.filename.lower().endswith(".csv") or b"," in head:
                kind = "csv"
            else:
                kind = "other"
            out.append((info.filename, info.file_size, kind))
    return out


def snake_case(name: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", name.strip().lower()).strip("_")


def build_unified(files: list[tuple[int, Path, str]]) -> tuple[int, int, list[tuple[str, str]]]:
    """Union every export into one Parquet file keyed by complaint ID, keeping the latest export.

    Returns (rows before de-duplication, rows after, schema).
    """
    con = duckdb.connect()
    con.execute(f"SET temp_directory = '{INTERIM / '.duckdb_tmp'}'")
    parts = []
    for number, path, kind in files:
        literal = str(path).replace("'", "''")
        reader = (
            f"read_json('{literal}', format='auto', records=true)"
            if kind == "json"
            else f"read_csv('{literal}', all_varchar=true, header=true, parallel=false)"
        )
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {reader}").fetchall()]
        select = ", ".join(
            '"' + c.replace('"', '""') + '"::VARCHAR AS ' + snake_case(c) for c in cols
        )
        parts.append(
            f"SELECT {select}, {number} AS export_number, '{path.name}' AS export_file "
            f"FROM {reader}"
        )
    con.execute(f"CREATE VIEW unioned AS {' UNION ALL BY NAME '.join(parts)}")
    before = con.execute("SELECT count(*) FROM unioned").fetchone()[0]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    con.execute(
        f"""
        COPY (
            SELECT * EXCLUDE (rn) FROM (
                SELECT *, row_number() OVER (
                    PARTITION BY complaint_id ORDER BY export_number DESC) AS rn
                FROM unioned
            ) WHERE rn = 1
        ) TO '{OUTPUT}' (FORMAT parquet, COMPRESSION zstd)
        """
    )
    after = con.execute(f"SELECT count(*) FROM '{OUTPUT}'").fetchone()[0]
    schema = [(r[0], r[1]) for r in con.execute(f"DESCRIBE SELECT * FROM '{OUTPUT}'").fetchall()]
    con.close()
    return before, after, schema


def download_all(client: PoliteClient) -> list[tuple[str, Path, object]]:
    links = list_archive_links(client)
    results = []
    for i, url in enumerate(links, 1):
        dest = RAW / url.rsplit("/", 1)[-1]
        result = download_with_progress(client, url, dest)
        log.info("[%d/%d] %s %s bytes", i, len(links), dest.name, f"{result.bytes:,}")
        results.append((url, dest, result))
    return results


def page_method(client: PoliteClient, convert: bool = True) -> list[ProvenanceRecord]:
    downloads = download_all(client)
    records, files = [], []
    for _url, zip_path, result in downloads:
        members = inner_format(zip_path)  # raises BadZipFile if the ZIP does not open
        extracted = extract_zip(zip_path, INTERIM / zip_path.stem)
        for name, _size, kind in members:
            path = next(p for p in extracted if p.name == Path(name).name)
            files.append((export_number(zip_path.name), path, kind))
        desc = "; ".join(f"{n} ({s:,} bytes, {k})" for n, s, k in members)
        records.append(
            ProvenanceRecord(
                source_id=SOURCE_ID,
                method="archive_page_links",
                url=result.final_url,
                path=str(zip_path.relative_to(REPO_ROOT)),
                bytes=result.bytes,
                sha256=result.sha256,
                notes=f"contains {desc}",
            )
        )
    if convert:
        before, after, schema = build_unified(files)
        log.info("Narratives: %s rows across exports, %s unique complaint IDs", before, after)
        for record in records:
            record.column_count = len(schema)
            record.schema_fingerprint = schema_fingerprint(schema)
        records[-1].row_count = after
        records[-1].notes += f"; unified rows before de-dup {before:,}, after {after:,}"
        # The unzipped CSVs (about 9 GB) are reproducible from the raw ZIPs, so free the disk.
        shutil.rmtree(INTERIM, ignore_errors=True)
    return records


def manual_method() -> list[ProvenanceRecord]:
    raise MethodUnavailableError(
        "Manual step: download each ZIP listed on "
        + _method("archive_page_links")["page_url"]
        + " into data/inbox/narratives/"
    )


def fetch() -> list[ProvenanceRecord]:
    with PoliteClient() as client:
        return run_methods(
            SOURCE_ID,
            [("archive_page_links", lambda: page_method(client)), ("manual", manual_method)],
        )
