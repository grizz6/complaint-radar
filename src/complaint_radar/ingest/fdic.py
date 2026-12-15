"""Source D, FDIC BankFind institutions and quarterly financials (dollar amounts in thousands)."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date
from typing import Any

import polars as pl

from complaint_radar.config import PROCESSED_DIR, RAW_DIR, REPO_ROOT, get_source
from complaint_radar.http_client import PoliteClient
from complaint_radar.ingest.common import run_methods
from complaint_radar.manifest import ProvenanceRecord, schema_fingerprint

log = logging.getLogger(__name__)

SOURCE_ID = "fdic"
RAW = RAW_DIR / SOURCE_ID
PROCESSED = PROCESSED_DIR / SOURCE_ID
QUARTERS = 8


def _method(name: str) -> dict:
    return next(m for m in get_source(SOURCE_ID)["methods"] if m["name"] == name)


def paginate(client: PoliteClient, url: str, params: dict[str, Any]) -> tuple[list[dict], int]:
    """Fetch every page of an FDIC endpoint. Returns (rows, total reported by the API)."""
    rows: list[dict] = []
    offset, total = 0, None
    limit = int(params.get("limit", 10000))
    while total is None or offset < total:
        page = client.get_json(url, params={**params, "offset": offset, "format": "json"})
        total = int(page["meta"]["total"])
        rows.extend(item["data"] for item in page["data"])
        offset += limit
        if not page["data"]:
            break
    return rows, total


def quarter_ends(latest: date, count: int) -> list[str]:
    """The latest `count` quarter-end dates as YYYYMMDD strings, newest first."""
    ends = []
    y, q = latest.year, (latest.month - 1) // 3 + 1
    for _ in range(count):
        month = q * 3
        day = 31 if month in (3, 12) else 30
        ends.append(f"{y}{month:02d}{day:02d}")
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    return ends


def _record(path, url, rows, df: pl.DataFrame, total: int, method: str) -> ProvenanceRecord:
    data = path.read_bytes()
    schema = [(c, str(t)) for c, t in df.schema.items()]
    return ProvenanceRecord(
        source_id=SOURCE_ID,
        method=method,
        url=url,
        path=str(path.relative_to(REPO_ROOT)),
        bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        row_count=len(rows),
        column_count=df.width,
        schema_fingerprint=schema_fingerprint(schema),
        notes=f"API meta.total={total}",
    )


def api_method(client: PoliteClient) -> list[ProvenanceRecord]:
    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    records = []

    inst = _method("institutions_api")
    rows, total = paginate(client, inst["url"], dict(inst["params"]))
    if len(rows) != total:
        raise RuntimeError(f"Institutions: got {len(rows)} rows, API reported {total}")
    raw_path = RAW / "institutions.json"
    raw_path.write_text(json.dumps(rows))
    df = pl.DataFrame(rows, infer_schema_length=None).with_columns(
        pl.col("REPDTE").str.strptime(pl.Date, "%m/%d/%Y")
    )
    df.write_parquet(PROCESSED / "institutions.parquet")
    records.append(_record(raw_path, inst["url"], rows, df, total, "institutions_api"))

    latest = df["REPDTE"].max()
    ends = quarter_ends(latest, QUARTERS)
    fin = _method("financials_api")
    params = dict(fin["params"])
    params["filters"] = f"REPDTE:[{ends[-1]} TO {ends[0]}]"
    rows, total = paginate(client, fin["url"], params)
    if len(rows) != total:
        raise RuntimeError(f"Financials: got {len(rows)} rows, API reported {total}")
    raw_path = RAW / "financials.json"
    raw_path.write_text(json.dumps(rows))
    df = pl.DataFrame(rows, infer_schema_length=None).with_columns(
        pl.col("REPDTE").str.strptime(pl.Date, "%Y%m%d")
    )
    df.write_parquet(PROCESSED / "financials.parquet")
    records.append(_record(raw_path, fin["url"], rows, df, total, "financials_api"))
    log.info("FDIC: latest report date %s, quarters %s to %s", latest, ends[-1], ends[0])
    return records


def card_balances_method(client: PoliteClient) -> list[ProvenanceRecord]:
    """Credit card loans held by each bank, at the latest quarter end and a year earlier."""
    RAW.mkdir(parents=True, exist_ok=True)
    method = _method("card_balances")
    latest = pl.read_parquet(PROCESSED / "financials.parquet")["REPDTE"].max()
    quarters = quarter_ends(latest, 5)
    rows: list[dict] = []
    total = 0
    for quarter in (quarters[0], quarters[4]):
        params = dict(method["params"])
        params["filters"] = params["filters"].format(quarter=quarter)
        page, count = paginate(client, method["url"], params)
        if len(page) != count:
            raise RuntimeError(f"Card balances: got {len(page)} rows, API reported {count}")
        rows += page
        total += count
    raw_path = RAW / "card_balances.json"
    raw_path.write_text(json.dumps(rows))
    df = card_balances(rows)
    df.write_parquet(PROCESSED / "card_balances.parquet")
    return [_record(raw_path, method["url"], rows, df, total, "card_balances")]


def card_balances(rows: list[dict]) -> pl.DataFrame:
    """One row per bank and quarter. The FDIC reports thousands of dollars."""
    return pl.DataFrame(rows, infer_schema_length=None).select(
        pl.col("CERT").cast(pl.Int64).alias("cert"),
        pl.col("REPDTE").cast(pl.String).str.strptime(pl.Date, "%Y%m%d").alias("quarter"),
        (pl.col("LNCRCD").cast(pl.Float64) * 1000).alias("card_balances"),
    )


def fetch_card_balances() -> list[ProvenanceRecord]:
    with PoliteClient() as client:
        return run_methods(SOURCE_ID, [("card_balances", lambda: card_balances_method(client))])


def fetch() -> list[ProvenanceRecord]:
    with PoliteClient() as client:
        return run_methods(
            SOURCE_ID, [("institutions_and_financials_api", lambda: api_method(client))]
        )
