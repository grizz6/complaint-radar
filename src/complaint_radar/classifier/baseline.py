"""The simple model every other model has to beat: word weights and logistic regression."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from complaint_radar.classifier.dataset import DATASET, load_split
from complaint_radar.classifier.evaluate import match_mix, score
from complaint_radar.classifier.tracking import TRACKING_URI, record_run

log = logging.getLogger(__name__)

MODEL_PATH = DATASET.parent / "baseline.joblib"
# How strongly to shrink word weights: larger means a simpler model.
PENALTIES = (3.0, 1.0, 0.3)


def make_vectorizer(min_df: int = 5) -> TfidfVectorizer:
    """Score words and two-word phrases; the XXXX that hides personal details is dropped."""
    return TfidfVectorizer(
        ngram_range=(1, 2),
        min_df=min_df,
        max_features=300_000,
        sublinear_tf=True,
        strip_accents="unicode",
        token_pattern=r"(?u)\b(?!x{2,}\b)[a-zA-Z]{2,}\b",
        dtype=np.float32,
    )


def train_baseline(
    dataset: Path = DATASET,
    model_path: Path = MODEL_PATH,
    tracking_uri: str = TRACKING_URI,
    min_df: int = 5,
) -> dict[str, Any]:
    """Choose settings on the validation set, then score once on each test set."""
    texts, products = load_split("train", dataset)
    validation_texts, validation_products = load_split("validation", dataset)
    vectorizer = make_vectorizer(min_df)
    # Full precision and a strict stopping rule, so that every training run gives the same model.
    train_x = vectorizer.fit_transform(texts).astype(np.float64)
    validation_x = vectorizer.transform(validation_texts)

    best: tuple[float, float, bool, LogisticRegression] | None = None
    for penalty in PENALTIES:
        model = LogisticRegression(alpha=penalty, max_iter=2000, tol=1e-6)
        model.fit(train_x, products)
        raw = model.predict_proba(validation_x)
        matched = match_mix(raw, model.classes_, products, validation_products)
        for use_mix, probabilities in ((False, raw), (True, matched)):
            result = score(validation_products, model.classes_[probabilities.argmax(axis=1)])
            log.info(
                "alpha=%s, matched mix=%s: macro F1 %.4f", penalty, use_mix, result["macro_f1"]
            )
            if best is None or result["macro_f1"] > best[0]:
                best = (result["macro_f1"], penalty, use_mix, model)
    assert best is not None
    validation_f1, penalty, use_mix, model = best

    results: dict[str, Any] = {
        "settings": {
            "model": "tfidf_logistic_regression",
            "alpha": penalty,
            "matched_mix": use_mix,
            "features": train_x.shape[1],
        },
        "validation_macro_f1": validation_f1,
    }
    for split in ("test", "test_2026"):
        split_texts, actual = load_split(split, dataset)
        probabilities = model.predict_proba(vectorizer.transform(split_texts))
        if use_mix:
            probabilities = match_mix(probabilities, model.classes_, products, validation_products)
        results[split] = score(actual, model.classes_[probabilities.argmax(axis=1)])

    joblib.dump({"vectorizer": vectorizer, "model": model}, model_path, compress=3)
    record_run("baseline", results, model_path.parent / "mlruns", tracking_uri)
    return results
