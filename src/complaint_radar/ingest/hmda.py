"""Source C, HMDA lender volumes from the FFIEC Data Browser API.

Applications are all LAR records except purchased loans (action taken 6). Originations are
action taken 1. Per-lender aggregations need one request per LEI and year, so this module pulls
them for the largest filers by record count, plus any LEIs passed in explicitly (for example,
lenders matched in the company crosswalk). Each response is cached as JSON for idempotency.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterable

import polars as pl

from complaint_radar.config import PROCESSED_DIR, RAW_DIR, REPO_ROOT, get_source
from complaint_radar.http_client import PoliteClient
from complaint_radar.ingest.common import run_methods
from complaint_radar.manifest import ProvenanceRecord, schema_fingerprint

log = logging.getLogger(__name__)

SOURCE_ID = "hmda"
RAW = RAW_DIR / SOURCE_ID
PROCESSED = PROCESSED_DIR / SOURCE_ID
TOP_N_LENDERS = 300
ACTIONS = "1,2,3,4,5,6,7,8"


def _method(name: str) -> dict:
    return next(m for m in get_source(SOURCE_ID)["methods"] if m["name"] == name)


def summarize_aggregations(aggs: list[dict]) -> dict[str, float]:
    """Turn the per-action aggregation list into application and origination totals."""
    by_action = {str(a["actions_taken"]): a for a in aggs}
    applications = sum(int(a["count"]) for k, a in by_action.items() if k != "6")
    orig = by_action.get("1", {"count": 0, "sum": 0.0})
    return {
        "lar_records": sum(int(a["count"]) for a in aggs),
        "applications": applications,
        "originations": int(orig["count"]),
        "originated_amount": float(orig["sum"]),
        "purchased_loans": int(by_action.get("6", {"count": 0})["count"]),
    }


def fetch_filers(client: PoliteClient, year: int) -> tuple[ProvenanceRecord, pl.DataFrame]:
    method = _method("data_browser_filers")
    response = client.get(method["url"], params={"years": year})
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / f"filers_{year}.json"
    path.write_bytes(response.content)
    rows = response.json()["institutions"]
    df = pl.DataFrame(rows).rename({"count": "lar_records", "period": "year"})
    record = ProvenanceRecord(
        source_id=SOURCE_ID,
        method="data_browser_filers",
        url=str(response.url),
        path=str(path.relative_to(REPO_ROOT)),
        bytes=len(response.content),
        sha256=hashlib.sha256(response.content).hexdigest(),
        row_count=df.height,
        column_count=df.width,
        schema_fingerprint=schema_fingerprint([(c, str(t)) for c, t in df.schema.items()]),
        notes=f"{year} filers",
    )
    return record, df


def fetch_lei_aggregations(
    client: PoliteClient, leis: Iterable[str], year: int
) -> list[dict[str, object]]:
    """Per-LEI totals for one year, using cached responses where they exist."""
    method = _method("data_browser_lei_aggregations")
    cache_dir = RAW / f"aggregations_{year}"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for i, lei in enumerate(leis, 1):
        cache = cache_dir / f"{lei}.json"
        if cache.exists():
            payload = json.loads(cache.read_text())
        else:
            params = {"years": year, "leis": lei, "actions_taken": ACTIONS}
            payload = client.get_json(method["url"], params=params)
            if payload.get("parameters", {}).get("lei") != lei:
                raise RuntimeError(f"Aggregation response did not echo LEI {lei}: {payload}")
            cache.write_text(json.dumps(payload))
        out.append({"lei": lei, "year": year, **summarize_aggregations(payload["aggregations"])})
        if i % 50 == 0:
            log.info("HMDA %d: %d LEIs aggregated", year, i)
    return out


def build(
    client: PoliteClient, years: list[int], extra_leis: Iterable[str] = ()
) -> list[ProvenanceRecord]:
    records: list[ProvenanceRecord] = []
    filers, totals = [], []
    extra = list(dict.fromkeys(extra_leis))
    for year in years:
        record, df = fetch_filers(client, year)
        records.append(record)
        filers.append(df)
        top = df.sort("lar_records", descending=True).head(TOP_N_LENDERS)["lei"].to_list()
        wanted = list(dict.fromkeys(top + [lei for lei in extra if lei in set(df["lei"])]))
        totals.extend(fetch_lei_aggregations(client, wanted, year))
    PROCESSED.mkdir(parents=True, exist_ok=True)
    pl.concat(filers).write_parquet(PROCESSED / "filers.parquet")
    agg = pl.DataFrame(totals).join(
        pl.concat(filers).select("lei", "year", "name"), on=["lei", "year"], how="left"
    )
    agg.write_parquet(PROCESSED / "lender_volumes.parquet")
    log.info("HMDA: %d lender-year rows with aggregations", agg.height)
    return records


def fetch(extra_leis: Iterable[str] = ()) -> list[ProvenanceRecord]:
    years = [int(y) for y in get_source(SOURCE_ID)["years"]]
    with PoliteClient() as client:
        return run_methods(
            SOURCE_ID, [("data_browser_api", lambda: build(client, years, extra_leis))]
        )
