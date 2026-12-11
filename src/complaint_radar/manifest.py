"""Provenance records: data/manifest.json plus a readable line in docs/data_access_log.md."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from complaint_radar.config import ACCESS_LOG_PATH, MANIFEST_PATH

log = logging.getLogger(__name__)


def schema_fingerprint(columns: list[tuple[str, str]]) -> str:
    """Stable short hash of (column name, type) pairs, so schema drift is easy to spot."""
    text = "|".join(f"{name}:{dtype}" for name, dtype in columns)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ProvenanceRecord:
    source_id: str
    method: str
    url: str
    path: str
    bytes: int
    sha256: str
    row_count: int | None = None
    column_count: int | None = None
    schema_fingerprint: str | None = None
    notes: str = ""
    retrieved_at: str = field(default_factory=utc_now)


def load_manifest(path: Path = MANIFEST_PATH) -> list[dict]:
    if not path.exists():
        return []
    return json.loads(path.read_text())


def append_record(
    record: ProvenanceRecord,
    manifest_path: Path = MANIFEST_PATH,
    log_path: Path = ACCESS_LOG_PATH,
) -> None:
    """Append one record to the manifest and one row to the access log."""
    records = load_manifest(manifest_path)
    records.append(asdict(record))
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(records, indent=2) + "\n")

    def cell(value: object) -> str:
        return "" if value is None else " ".join(str(value).replace("|", "/").split())

    row = (
        f"| {record.retrieved_at} | {record.source_id} | {record.method} | {cell(record.url)} "
        f"| {record.bytes:,} | {record.sha256[:12]} | {cell(record.row_count)} "
        f"| {cell(record.column_count)} | {cell(record.notes)} |\n"
    )
    with log_path.open("a") as fh:
        fh.write(row)
    log.info("Recorded provenance for %s", record.path)
