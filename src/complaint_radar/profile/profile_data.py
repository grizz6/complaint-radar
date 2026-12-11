"""Dataset profiling: writes docs/data_profile.md and small samples in data/samples/."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from complaint_radar.config import (
    DOCS_DIR,
    PROCESSED_DIR,
    RAW_DIR,
    REFERENCE_DIR,
    REPO_ROOT,
    SAMPLES_DIR,
)
from complaint_radar.validate.checks import parquet_rel

log = logging.getLogger(__name__)

SAMPLE_ROWS = 500
NARRATIVE_CHARS = 300
TOP_N = 10


@dataclass
class Dataset:
    source_id: str
    name: str
    path: Path
    raw_paths: list[Path]
    date_cols: list[str] = field(default_factory=list)
    categorical: list[str] = field(default_factory=list)
    key: list[str] = field(default_factory=list)
    sample_name: str | None = None
    text_cols: list[str] = field(default_factory=list)


def datasets() -> list[Dataset]:
    p, r = PROCESSED_DIR, RAW_DIR
    return [
        Dataset(
            "cfpb_complaints",
            "CFPB complaints",
            p / "cfpb_complaints",
            [r / "cfpb_complaints/complaints.csv.zip"],
            ["date_received", "date_sent_to_company"],
            [
                "product",
                "issue",
                "company",
                "state",
                "submitted_via",
                "company_response_to_consumer",
                "timely_response",
                "tags",
            ],
            ["complaint_id"],
            "cfpb_complaints_sample.csv",
        ),
        Dataset(
            "cfpb_narratives",
            "CFPB narratives archive",
            p / "cfpb_narratives/narratives.parquet",
            sorted((r / "cfpb_narratives").glob("*.zip")),
            ["date_received"],
            ["product", "company", "export_file"],
            ["complaint_id"],
            "cfpb_narratives_sample.csv",
            ["consumer_complaint_narrative"],
        ),
        Dataset(
            "fdic",
            "FDIC institutions",
            p / "fdic/institutions.parquet",
            [r / "fdic/institutions.json"],
            ["REPDTE"],
            ["NAMEHCR", "STNAME", "BKCLASS"],
            ["CERT"],
            "fdic_institutions_sample.csv",
        ),
        Dataset(
            "fdic",
            "FDIC quarterly financials",
            p / "fdic/financials.parquet",
            [r / "fdic/financials.json"],
            ["REPDTE"],
            [],
            ["CERT", "REPDTE"],
        ),
        Dataset(
            "hmda",
            "HMDA filers",
            p / "hmda/filers.parquet",
            sorted((r / "hmda").glob("filers_*.json")),
            [],
            ["year"],
            ["lei", "year"],
            "hmda_filers_sample.csv",
        ),
        Dataset(
            "hmda",
            "HMDA lender volumes",
            p / "hmda/lender_volumes.parquet",
            [],
            [],
            ["year"],
            ["lei", "year"],
            "hmda_lender_volumes_sample.csv",
        ),
        Dataset(
            "census",
            "Census state population",
            p / "census/state_population.parquet",
            sorted((r / "census").glob("*")),
            [],
            [],
            ["state_fips"],
            "census_state_population_sample.csv",
        ),
    ]


def _size(paths: list[Path]) -> int:
    total = 0
    for path in paths:
        if path.is_dir():
            total += sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
        elif path.exists():
            total += path.stat().st_size
    return total


def _mb(n: int) -> str:
    return f"{n / 1024 / 1024:,.1f} MB"


def _q(col: str) -> str:
    return '"' + col.replace('"', '""') + '"'


def profile_one(ds: Dataset, con: duckdb.DuckDBPyConnection) -> list[str]:
    rel = parquet_rel(ds.path)
    schema = con.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()
    rows = con.execute(f"SELECT count(*) FROM {rel}").fetchone()[0]
    lines = [
        f"## {ds.name}",
        "",
        f"- Source id: `{ds.source_id}`; processed: `{ds.path.relative_to(REPO_ROOT)}`",
        f"- Raw size: {_mb(_size(ds.raw_paths))} in {len(ds.raw_paths)} file(s); "
        f"processed size: {_mb(_size([ds.path]))}",
        f"- Rows: {rows:,}; columns: {len(schema)}",
    ]
    if ds.key:
        keys = ", ".join(_q(k) for k in ds.key)
        distinct = con.execute(
            f"SELECT count(*) FROM (SELECT DISTINCT {keys} FROM {rel})"
        ).fetchone()[0]
        lines.append(
            f"- Duplicates on key ({', '.join(ds.key)}): {rows - distinct:,} "
            f"({distinct:,} distinct keys)"
        )
    for col in ds.date_cols:
        lo, hi = con.execute(f"SELECT min({_q(col)}), max({_q(col)}) FROM {rel}").fetchone()
        lines.append(f"- `{col}` range: {lo} to {hi}")
    lines += [
        "",
        "| Column | Type | Null or blank | Null rate | Distinct |",
        "|---|---|---|---|---|",
    ]
    for col, dtype, *_ in schema:
        blank = f"NULLIF(trim(CAST({_q(col)} AS VARCHAR)), '')"
        nulls, distinct = con.execute(
            f"SELECT count(*) - count({blank}), approx_count_distinct({_q(col)}) FROM {rel}"
        ).fetchone()
        rate = nulls / rows if rows else 0
        lines.append(f"| {col} | {dtype} | {nulls:,} | {rate:.2%} | ~{distinct:,} |")
    for col in ds.categorical:
        top = con.execute(
            f"SELECT {_q(col)} AS v, count(*) AS n FROM {rel} "
            f"GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP_N}"
        ).fetchall()
        lines += ["", f"Top {TOP_N} `{col}`:", "", "| Value | Rows | Share |", "|---|---|---|"]
        for value, n in top:
            text = str(value).replace("|", "/") if value is not None else "(null)"
            lines.append(f"| {text} | {n:,} | {n / rows:.2%} |")
    lines.append("")
    return lines


def write_sample(ds: Dataset, con: duckdb.DuckDBPyConnection) -> None:
    if not ds.sample_name:
        return
    rel = parquet_rel(ds.path)
    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()]
    exprs = [
        f"left({_q(c)}, {NARRATIVE_CHARS}) AS {_q(c)}" if c in ds.text_cols else _q(c) for c in cols
    ]
    where = ""
    if ds.text_cols:  # prefer rows that actually carry text, so tests see real narratives
        where = f"WHERE NULLIF(trim({_q(ds.text_cols[0])}), '') IS NOT NULL"
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    out = SAMPLES_DIR / ds.sample_name
    con.execute(
        f"""
        COPY (SELECT {", ".join(exprs)} FROM (SELECT * FROM {rel} {where})
              USING SAMPLE reservoir({SAMPLE_ROWS} ROWS) REPEATABLE (42))
        TO '{out}' (HEADER, DELIMITER ',')
        """
    )
    log.info("Wrote sample %s", out.name)


def join_coverage(con: duckdb.DuckDBPyConnection) -> list[str]:
    """How much of each source's key space is reachable from the others."""
    lines = ["## Join key coverage", ""]
    complaints = parquet_rel(PROCESSED_DIR / "cfpb_complaints")
    narratives = PROCESSED_DIR / "cfpb_narratives/narratives.parquet"
    if narratives.exists():
        n = parquet_rel(narratives)
        total, matched = con.execute(
            f"""
            SELECT count(*), count(c.complaint_id)
            FROM (SELECT DISTINCT CAST(complaint_id AS BIGINT) AS id FROM {n}
                  WHERE NULLIF(trim(consumer_complaint_narrative), '') IS NOT NULL) x
            LEFT JOIN (SELECT complaint_id FROM {complaints}) c ON c.complaint_id = x.id
            """
        ).fetchone()
        lines.append(
            f"- Narratives with text whose complaint ID exists in Source A: {matched:,} of "
            f"{total:,} ({matched / total:.2%})"
        )
    codes = REFERENCE_DIR / "state_codes.csv"
    total, matched, top_other = con.execute(
        f"""
        WITH c AS (SELECT state FROM {complaints}),
             r AS (SELECT postal FROM read_csv('{codes}', all_varchar=true))
        SELECT count(*), count(*) FILTER (WHERE state IN (SELECT postal FROM r)),
               (SELECT string_agg(state || ' ' || n, ', ') FROM (
                   SELECT state, count(*) AS n FROM c WHERE state NOT IN (SELECT postal FROM r)
                   AND state IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 6))
        FROM c
        """
    ).fetchone()
    lines.append(
        f"- Complaint `state` values that map to a state, DC or Puerto Rico in "
        f"`data/reference/state_codes.csv` (the key for joining Census population): "
        f"{matched:,} of {total:,} ({matched / total:.2%}). Largest other values: {top_other}."
    )
    lines += [
        "- Company names: CFPB uses free-text company names, FDIC uses CERT numbers with holding "
        "company names, HMDA uses LEIs. There is no shared key; see the company crosswalk "
        "(Step 0.7).",
        "",
    ]
    return lines


def run(source_ids: list[str]) -> None:
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Data profile",
        "",
        f"Generated by `uv run complaint-radar profile --all` on {stamp}. Every number below was "
        "computed from the downloaded data. Distinct counts are approximate (HyperLogLog).",
        "",
    ]
    for ds in datasets():
        if ds.source_id not in source_ids:
            continue
        if not ds.path.exists():
            lines += [f"## {ds.name}", "", "Not available (source BLOCKED or not fetched).", ""]
            continue
        log.info("Profiling %s", ds.name)
        lines += profile_one(ds, con)
        write_sample(ds, con)
    lines += join_coverage(con)
    (DOCS_DIR / "data_profile.md").write_text("\n".join(lines))
    con.close()
