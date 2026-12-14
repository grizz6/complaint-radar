"""Build the training, validation and test sets for the complaint classifier.

Many complaints are copies of template letters. A copy in both the training and test sets
would let a model score well by remembering it, so only the first complaint with a given
text, or a given opening, is kept. The sets are then split by date, oldest first.
"""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from complaint_radar.config import PROCESSED_DIR

log = logging.getLogger(__name__)

NARRATIVES = PROCESSED_DIR / "cfpb_narratives" / "narratives.parquet"
DATASET = PROCESSED_DIR / "classifier" / "dataset.parquet"

# The first full month after the CFPB's August 2023 change to its product names.
START = "2023-09-01"
# Each split ends the day before the next one starts. Almost no credit reporting texts were
# published from January 2026, so 2026 is a separate test of how models handle that change.
SPLITS = {
    "train": "2025-07-01",
    "validation": "2025-10-01",
    "test": "2026-01-01",
    "test_2026": "2026-08-01",
}
# Shorter texts say too little, and openings this long rarely match by chance.
MIN_LETTERS = 30
OPENING_LETTERS = 100
# Credit reporting outnumbers the smallest product about 70 to 1 without a limit.
MAX_TRAIN_PER_PRODUCT = 30_000


def build_dataset(
    source: Path = NARRATIVES,
    output: Path = DATASET,
    max_per_product: int = MAX_TRAIN_PER_PRODUCT,
) -> dict[str, int]:
    """Write one Parquet file with a `split` column and return the rows in each split."""
    output.parent.mkdir(parents=True, exist_ok=True)
    split = "\n".join(f"WHEN received < DATE '{end}' THEN '{name}'" for name, end in SPLITS.items())
    last_day = list(SPLITS.values())[-1]
    with duckdb.connect() as con:
        con.execute("SET memory_limit = '9GB'")
        con.execute(
            f"""
            COPY (
                WITH texts AS (
                    SELECT
                        complaint_id,
                        CAST(date_received AS DATE) AS received,
                        product,
                        consumer_complaint_narrative AS text,
                        -- Letters only, without the XXXX that hides personal details.
                        regexp_replace(
                            regexp_replace(lower(consumer_complaint_narrative), 'x{{2,}}', '', 'g'),
                            '[^a-z]+', '', 'g'
                        ) AS letters
                    FROM read_parquet(?)
                    WHERE date_received >= '{START}' AND date_received < '{last_day}'
                ),
                first_copies AS (
                    SELECT * FROM texts
                    WHERE length(letters) >= {MIN_LETTERS}
                    QUALIFY row_number() OVER (
                        PARTITION BY left(letters, {OPENING_LETTERS})
                        ORDER BY received, complaint_id
                    ) = 1
                ),
                labeled AS (
                    SELECT complaint_id, received, product, text, CASE {split} END AS split
                    FROM first_copies
                )
                SELECT * FROM labeled
                QUALIFY split <> 'train' OR row_number() OVER (
                    PARTITION BY split, product ORDER BY md5(complaint_id)
                ) <= {max_per_product}
                ORDER BY md5(complaint_id)
            ) TO '{output}' (FORMAT parquet, COMPRESSION zstd)
            """,
            [str(source)],
        )
        rows = con.execute(
            "SELECT split, count(*) FROM read_parquet(?) GROUP BY split", [str(output)]
        ).fetchall()
    counts = {name: dict(rows).get(name, 0) for name in SPLITS}
    log.info("Classifier dataset: %s", counts)
    return counts


def load_split(split: str, path: Path = DATASET) -> tuple[list[str], list[str]]:
    """Return the texts and products of one split."""
    if split not in SPLITS:
        raise ValueError(f"Unknown split {split!r}; expected one of {list(SPLITS)}")
    with duckdb.connect() as con:
        rows = con.execute(
            "SELECT text, product FROM read_parquet(?) WHERE split = ? ORDER BY md5(complaint_id)",
            [str(path), split],
        ).fetchall()
    return [row[0] for row in rows], [row[1] for row in rows]
