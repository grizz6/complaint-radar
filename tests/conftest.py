import hashlib
import json
import shutil
from pathlib import Path

import duckdb
import pytest

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"


@pytest.fixture
def samples() -> Path:
    """Small Parquet samples (500 rows each) written by `complaint-radar profile --all`."""
    if not any(SAMPLES.glob("*.parquet")):
        pytest.skip("data/samples/ has no sample files; run `complaint-radar profile --all`")
    return SAMPLES


def sample_rel(path: Path) -> str:
    """FROM clause for a Parquet sample file."""
    return f"read_parquet('{path}')"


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

    def list_files(self, prefix):
        found = sorted(f for f in (self.root / prefix).rglob("*") if f.is_file())
        return {
            str(f.relative_to(self.root)): hashlib.sha256(f.read_bytes()).hexdigest() for f in found
        }

    def download(self, key, path) -> None:
        shutil.copy(self.root / key, path)
