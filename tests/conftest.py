from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"


@pytest.fixture
def samples() -> Path:
    """Sample files are generated locally by `complaint-radar profile` and never committed
    (the repository stores no CSV files), so tests that need them skip in CI."""
    if not any(SAMPLES.glob("*.csv")):
        pytest.skip("data/samples/ has no sample files; run `complaint-radar profile --all`")
    return SAMPLES


def csv_rel(path: Path, text_columns: tuple[str, ...] = ()) -> str:
    """FROM clause for a sample CSV; text_columns are kept as VARCHAR (no auto type sniffing)."""
    types = ", ".join(f"'{c}': 'VARCHAR'" for c in text_columns)
    return f"read_csv('{path}', header=true, types={{{types}}})"
