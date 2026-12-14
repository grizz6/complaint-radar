"""The final classifier: word weights and a linear support vector machine (SVM)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import joblib
from sklearn.calibration import CalibratedClassifierCV
from sklearn.svm import LinearSVC

from complaint_radar.classifier.baseline import make_vectorizer
from complaint_radar.classifier.dataset import DATASET, load_split
from complaint_radar.classifier.evaluate import score
from complaint_radar.classifier.tracking import TRACKING_URI, record_run

log = logging.getLogger(__name__)

MODEL_PATH = DATASET.parent / "svm.joblib"
# How closely to follow the training complaints: smaller means a simpler model.
SETTINGS = (0.1, 0.3, 1.0)


def make_model(c: float) -> CalibratedClassifierCV:
    """An SVM gives scores without a scale, so a second step turns them into probabilities.

    That step learns from training complaints the SVM had not seen, in three rounds. One SVM
    trained on every training complaint then does the sorting.
    """
    return CalibratedClassifierCV(LinearSVC(C=c, random_state=0), cv=3, ensemble=False)


def train_svm(
    dataset: Path = DATASET,
    model_path: Path = MODEL_PATH,
    tracking_uri: str = TRACKING_URI,
    min_df: int = 5,
) -> dict[str, Any]:
    """Choose the setting on the validation set, then score once on each test set.

    Unlike the baseline, the answers are never adjusted to a product mix, because the mix of
    future complaints is not known.
    """
    texts, products = load_split("train", dataset)
    validation_texts, validation_products = load_split("validation", dataset)
    vectorizer = make_vectorizer(min_df)
    train_x = vectorizer.fit_transform(texts)
    validation_x = vectorizer.transform(validation_texts)

    best: dict[str, Any] = {"f1": -1.0}
    for c in SETTINGS:
        model = make_model(c).fit(train_x, products)
        f1 = score(validation_products, model.predict(validation_x))["macro_f1"]
        log.info("C=%s: macro F1 %.4f", c, f1)
        if f1 > best["f1"]:
            best = {"f1": f1, "c": c, "model": model}

    results: dict[str, Any] = {
        "settings": {"model": "tfidf_linear_svm", "C": best["c"], "features": train_x.shape[1]},
        "validation_macro_f1": best["f1"],
    }
    for split in ("test", "test_2026"):
        split_texts, actual = load_split(split, dataset)
        results[split] = score(actual, best["model"].predict(vectorizer.transform(split_texts)))

    joblib.dump({"vectorizer": vectorizer, "model": best["model"]}, model_path, compress=3)
    record_run("linear_svm_final", results, model_path.parent / "mlruns", tracking_uri)
    return results
