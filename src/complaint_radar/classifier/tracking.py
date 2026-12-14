"""Record every training run in the same place, so models can be compared later."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mlflow

from complaint_radar.config import DATA_DIR

TRACKING_URI = f"sqlite:///{DATA_DIR / 'mlflow.db'}"
EXPERIMENT = "complaint-classifier"


def record_run(
    name: str, results: dict[str, Any], artifacts_dir: Path, tracking_uri: str = TRACKING_URI
) -> None:
    """Save the settings, main scores and full results of one run."""
    mlflow.set_tracking_uri(tracking_uri)
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        # Without a location MLflow writes its files into the current folder.
        mlflow.create_experiment(EXPERIMENT, artifacts_dir.as_uri())
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name=name):
        mlflow.log_params(results["settings"])
        mlflow.log_metric("validation_macro_f1", results["validation_macro_f1"])
        for split in ("test", "test_2026"):
            mlflow.log_metric(f"{split}_macro_f1", results[split]["macro_f1"])
            mlflow.log_metric(f"{split}_accuracy", results[split]["accuracy"])
        mlflow.log_dict(results, "results.json")
