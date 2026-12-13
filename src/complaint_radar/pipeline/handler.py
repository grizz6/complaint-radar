"""AWS Lambda entry point: refresh the complaints, then rebuild the results that depend on them."""

from __future__ import annotations

import json
import logging
import os
import resource
import tempfile
from pathlib import Path
from typing import Any

from complaint_radar.pipeline.daily_refresh import S3Store, refresh
from complaint_radar.pipeline.results import build_results

log = logging.getLogger(__name__)

SQL_BUNDLE = Path(__file__).with_name("results_sql.json")


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Any exception marks the run as failed, which triggers the alert email."""
    logging.getLogger().setLevel(logging.INFO)
    store = S3Store(os.environ["DATA_BUCKET"])
    memory_limit = os.environ["DUCKDB_MEMORY"]
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        complaints = refresh(os.environ["SOURCE_URL"], store, Path(tmp), memory_limit=memory_limit)
    log.info("Complaints: %s", json.dumps(complaints))
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        bundle = json.loads(SQL_BUNDLE.read_text())
        results = build_results(store, Path(tmp), bundle, memory_limit=memory_limit)
    # AWS's own "Max Memory Used" may include file cache, so log what the process itself needed.
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024  # kilobytes on Linux
    log.info("Results: %s. Process peak memory: %d MB", json.dumps(results), peak_mb)
    return {"complaints": complaints, "results": results}
