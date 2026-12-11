"""Source E, Census state population.

Method order: (1) the ACS 5-year API, which now requires a free key in .env; (2) the Vintage
population estimates CSV from www2.census.gov, which currently rejects automated requests;
(3) the same Census Bureau estimates republished by FRED (St. Louis Fed), no key needed;
(4) a copy of the Census CSV placed by hand in data/inbox/census/.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
from pathlib import Path

import duckdb
import httpx
import polars as pl

from complaint_radar.config import (
    INBOX_DIR,
    PROCESSED_DIR,
    RAW_DIR,
    REPO_ROOT,
    get_source,
    load_settings,
)
from complaint_radar.http_client import PoliteClient
from complaint_radar.ingest.common import (
    MethodUnavailableError,
    download_with_progress,
    run_methods,
)
from complaint_radar.manifest import ProvenanceRecord, schema_fingerprint
from complaint_radar.reference import STATE_CODES

log = logging.getLogger(__name__)

SOURCE_ID = "census"
RAW = RAW_DIR / SOURCE_ID
PROCESSED = PROCESSED_DIR / SOURCE_ID
INBOX = INBOX_DIR / SOURCE_ID
OUTPUT = PROCESSED / "state_population.parquet"


def _method(name: str) -> dict:
    return next(m for m in get_source(SOURCE_ID)["methods"] if m["name"] == name)


def redact(text: str, secret: str) -> str:
    """Remove a secret from text before it reaches a log or the access log."""
    return text.replace(secret, "REDACTED") if secret else text


def acs5_method(client: PoliteClient) -> list[ProvenanceRecord]:
    key = load_settings().census_api_key
    if not key:
        raise MethodUnavailableError("CENSUS_API_KEY is not set in .env (the API requires a key)")
    method = _method("acs5_api")
    params = {"get": "NAME,B01003_001E", "for": "state:*", "key": key}
    try:
        response = client.get(method["url"], params=params)
    except Exception as exc:  # error text includes the request URL, which contains the key
        raise RuntimeError(redact(str(exc), key)) from None
    rows = response.json()
    header, body = rows[0], rows[1:]
    df = pl.DataFrame(body, schema=header, orient="row").select(
        pl.col("state").alias("state_fips"),
        pl.col("NAME").alias("state_name"),
        pl.col("B01003_001E").cast(pl.Int64).alias("population"),
        pl.lit(int(method["url"].split("/")[4])).alias("population_year"),
    )
    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    raw_path = RAW / "acs5_state_population.json"
    raw_path.write_text(json.dumps(rows))
    df.sort("state_fips").write_parquet(OUTPUT)
    data = raw_path.read_bytes()
    return [
        ProvenanceRecord(
            source_id=SOURCE_ID,
            method="acs5_api",
            url=method["url"] + "?get=NAME,B01003_001E&for=state:*",  # key left out on purpose
            path=str(raw_path.relative_to(REPO_ROOT)),
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            row_count=df.height,
            column_count=len(header),
            schema_fingerprint=schema_fingerprint([(c, "VARCHAR") for c in header]),
            notes="ACS 5-year total population (B01003_001E)",
        )
    ]


def popest_csv_to_parquet(csv_path: Path) -> tuple[int, int, str, list[tuple[str, str]]]:
    """Keep state-level rows (SUMLEV 040) and the latest POPESTIMATE column.

    Returns (raw rows, state rows, population column used, raw schema).
    """
    con = duckdb.connect()
    literal = str(csv_path).replace("'", "''")
    con.execute(f"CREATE TABLE raw AS SELECT * FROM read_csv('{literal}', all_varchar=true)")
    columns = [r[0] for r in con.execute("DESCRIBE raw").fetchall()]
    pop_cols = sorted(c for c in columns if c.startswith("POPESTIMATE") and c[11:].isdigit())
    if not pop_cols:
        raise ValueError(f"No POPESTIMATEyyyy column in {csv_path.name}: {columns[:10]}")
    latest = pop_cols[-1]
    con.execute(
        f"""
        CREATE TABLE states AS
        SELECT STATE AS state_fips, NAME AS state_name,
               CAST({latest} AS BIGINT) AS population, {int(latest[11:])} AS population_year
        FROM raw WHERE SUMLEV = '040' ORDER BY state_fips
        """
    )
    PROCESSED.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY states TO '{OUTPUT}' (FORMAT parquet)")
    raw_rows = con.execute("SELECT count(*) FROM raw").fetchone()[0]
    state_rows = con.execute("SELECT count(*) FROM states").fetchone()[0]
    schema = [(r[0], r[1]) for r in con.execute("DESCRIBE raw").fetchall()]
    con.close()
    return raw_rows, state_rows, latest, schema


def _popest_record(path: Path, url: str, method: str, sha: str) -> ProvenanceRecord:
    raw_rows, state_rows, latest, schema = popest_csv_to_parquet(path)
    return ProvenanceRecord(
        source_id=SOURCE_ID,
        method=method,
        url=url,
        path=str(path.relative_to(REPO_ROOT)),
        bytes=path.stat().st_size,
        sha256=sha,
        row_count=raw_rows,
        column_count=len(schema),
        schema_fingerprint=schema_fingerprint(schema),
        notes=f"{state_rows} state-level rows (SUMLEV 040); population column {latest}",
    )


def popest_method(client: PoliteClient) -> list[ProvenanceRecord]:
    url = _method("popest_state_csv")["url"]
    dest = RAW / url.rsplit("/", 1)[-1]
    result = download_with_progress(client, url, dest)
    return [_popest_record(dest, result.final_url, "popest_state_csv", result.sha256)]


def parse_fred_series(text: str, series_id: str) -> list[tuple[int, int]]:
    """FRED CSV (observation_date, value in thousands) -> [(year, persons)], skipping blanks."""
    df = pl.read_csv(io.StringIO(text), infer_schema_length=0)
    if df.columns != ["observation_date", series_id]:
        raise ValueError(f"Unexpected FRED columns for {series_id}: {df.columns}")
    out = []
    for day, value in df.iter_rows():
        if value in (None, "", "."):
            continue
        out.append((int(day[:4]), round(float(value) * 1000)))
    return out


def fred_method(client: PoliteClient) -> list[ProvenanceRecord]:
    method = _method("fred_state_population")
    raw: dict[str, str] = {}
    rows: list[dict[str, object]] = []
    missing: list[str] = []
    for postal, (fips, name) in STATE_CODES.items():
        series_id = f"{postal}POP"
        try:
            response = client.get(method["url"], params={"id": series_id})
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                missing.append(series_id)
                continue
            raise
        raw[series_id] = response.text
        for year, persons in parse_fred_series(response.text, series_id):
            rows.append(
                {"state_fips": fips, "state_name": name, "year": year, "population": persons}
            )
    df = pl.DataFrame(rows)
    latest = df.group_by("state_fips").agg(pl.col("year").max())["year"].min()
    states = (
        df.filter(pl.col("year") == latest)
        .rename({"year": "population_year"})
        .select("state_fips", "state_name", "population", "population_year")
        .sort("state_fips")
    )
    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    raw_path = RAW / "fred_state_population.json"
    raw_path.write_text(json.dumps(raw, indent=1, sort_keys=True))
    states.write_parquet(OUTPUT)
    df.write_parquet(PROCESSED / "state_population_history.parquet")
    data = raw_path.read_bytes()
    log.info("FRED: %d series, latest common year %d, missing %s", len(raw), latest, missing)
    return [
        ProvenanceRecord(
            source_id=SOURCE_ID,
            method="fred_state_population",
            url=method["url"] + "?id={postal}POP",
            path=str(raw_path.relative_to(REPO_ROOT)),
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            row_count=states.height,
            column_count=states.width,
            schema_fingerprint=schema_fingerprint([(c, str(t)) for c, t in states.schema.items()]),
            notes=(
                f"{len(raw)} FRED series (source: U.S. Census Bureau), population year {latest}; "
                f"not available: {', '.join(missing) or 'none'}"
            ),
        )
    ]


def inbox_method() -> list[ProvenanceRecord]:
    url = _method("popest_state_csv")["url"]
    name = url.rsplit("/", 1)[-1]
    src = INBOX / name
    if not src.exists():
        raise MethodUnavailableError(
            f"Manual step: open {url} in a browser and save it as data/inbox/census/{name}"
        )
    RAW.mkdir(parents=True, exist_ok=True)
    dest = RAW / name
    dest.write_bytes(src.read_bytes())
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    return [_popest_record(dest, url, "manual_inbox", sha)]


def fetch() -> list[ProvenanceRecord]:
    with PoliteClient() as client:
        return run_methods(
            SOURCE_ID,
            [
                ("acs5_api", lambda: acs5_method(client)),
                ("popest_state_csv", lambda: popest_method(client)),
                ("fred_state_population", lambda: fred_method(client)),
                ("manual_inbox", inbox_method),
            ],
        )
