from pathlib import Path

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
