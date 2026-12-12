"""Compiles the dbt project to plain SQL for the daily job to run."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

DBT_DIR = Path(__file__).resolve().parents[1] / "dbt"


def build_sql_bundle(data: str = "full") -> dict[str, Any]:
    """Models in dependency order and every data test, as {name, sql}."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env |= {"DBT_DATA": data, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    (DBT_DIR / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        command = ["uv", "run", "--locked", "dbt", "compile", "--profiles-dir", "."]
        result = subprocess.run(
            [*command, "--target-path", tmp], cwd=DBT_DIR, env=env, capture_output=True, text=True
        )
        if result.returncode:
            raise RuntimeError(f"dbt compile failed:\n{result.stdout[-3000:]}{result.stderr}")
        manifest = json.loads((Path(tmp) / "manifest.json").read_text())

    models = {k: n for k, n in manifest["nodes"].items() if n["resource_type"] == "model"}
    ordered: list[str] = []
    while len(ordered) < len(models):
        ready = sorted(
            key
            for key, node in models.items()
            if key not in ordered
            and all(d in ordered for d in node["depends_on"]["nodes"] if d in models)
        )
        ordered += ready
    tests = [n for n in manifest["nodes"].values() if n["resource_type"] == "test"]
    return {
        "database": models[ordered[0]]["database"],
        "models": [
            {
                "name": models[key]["name"],
                "is_result": models[key]["config"]["materialized"] == "table",
                "sql": models[key]["compiled_code"],
            }
            for key in ordered
        ],
        "tests": [
            {"name": t["name"], "sql": t["compiled_code"]}
            for t in sorted(tests, key=lambda t: t["name"])
        ],
    }
