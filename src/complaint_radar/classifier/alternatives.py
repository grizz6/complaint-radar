"""Other models that are not neural networks, tested the same way as the baseline."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.naive_bayes import MultinomialNB

from complaint_radar.classifier.baseline import make_vectorizer
from complaint_radar.classifier.dataset import DATASET, load_split
from complaint_radar.classifier.embed import EMBEDDINGS_DIR, load_embedded
from complaint_radar.classifier.evaluate import score_probabilities
from complaint_radar.classifier.tracking import TRACKING_URI, record_run

log = logging.getLogger(__name__)

SPLITS = ("train", "validation", "test", "test_2026")
TESTS = ("test", "test_2026")


def candidates(name: str) -> list[tuple[str, Any]]:
    """The settings to try for each model. The validation set picks one."""
    if name == "naive_bayes":
        return [(f"alpha={a}", MultinomialNB(alpha=a)) for a in (0.01, 0.1, 1.0)]
    return [
        (
            f"leaves={leaves}",
            HistGradientBoostingClassifier(
                max_iter=300, max_leaf_nodes=leaves, early_stopping=True, random_state=0
            ),
        )
        for leaves in (15, 31)
    ]


def compare(
    name: str,
    features: dict[str, Any],
    products: dict[str, list[str]],
    artifacts_dir: Path,
    tracking_uri: str,
) -> dict[str, Any]:
    """Choose settings on the validation set, then score once on each test set."""

    def score_split(model: Any, split: str, use_mix: bool) -> dict[str, Any]:
        return score_probabilities(
            model.predict_proba(features[split]),
            products[split],
            model.classes_,
            products["train"],
            products["validation"] if use_mix else None,
        )

    best: dict[str, Any] = {"f1": -1.0}
    for setting, model in candidates(name):
        started = time.monotonic()
        model.fit(features["train"], products["train"])
        minutes = (time.monotonic() - started) / 60
        for use_mix in (False, True):
            f1 = score_split(model, "validation", use_mix)["macro_f1"]
            log.info(
                "%s %s, matched mix=%s: macro F1 %.4f (%.1f min)",
                name,
                setting,
                use_mix,
                f1,
                minutes,
            )
            if f1 > best["f1"]:
                best = {"f1": f1, "setting": setting, "mix": use_mix, "model": model}

    results: dict[str, Any] = {
        "settings": {"model": name, "setting": best["setting"], "matched_mix": best["mix"]},
        "validation_macro_f1": best["f1"],
        **{split: score_split(best["model"], split, best["mix"]) for split in TESTS},
    }
    record_run(name, results, artifacts_dir, tracking_uri)
    return results


def train_alternatives(
    dataset: Path = DATASET,
    embeddings_dir: Path = EMBEDDINGS_DIR,
    tracking_uri: str = TRACKING_URI,
    min_df: int = 5,
) -> dict[str, dict[str, Any]]:
    """Train and score every alternative on the same complaints."""
    artifacts_dir = dataset.parent / "mlruns"
    loaded = {split: load_split(split, dataset) for split in SPLITS}
    products = {split: labels for split, (_, labels) in loaded.items()}

    vectorizer = make_vectorizer(min_df).fit(loaded["train"][0])
    words = {split: vectorizer.transform(texts) for split, (texts, _) in loaded.items()}
    results = {"naive_bayes": compare("naive_bayes", words, products, artifacts_dir, tracking_uri)}
    del words, loaded

    # Trees handle 300,000 word columns badly, so they read the same 384 numbers as the network.
    numbers: dict[str, np.ndarray] = {
        split: load_embedded(split, dataset, embeddings_dir)[0] for split in SPLITS
    }
    results["gradient_boosting"] = compare(
        "gradient_boosting", numbers, products, artifacts_dir, tracking_uri
    )
    return results
