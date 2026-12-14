"""Checks for the complaint classifier, on small made-up complaints."""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
import pytest

from complaint_radar.classifier.baseline import make_vectorizer, train_baseline
from complaint_radar.classifier.dataset import build_dataset, load_split
from complaint_radar.classifier.evaluate import match_mix, score

LETTER = "Please remove these accounts from my credit file because they do not belong to me. " * 3
WORDS = ["apple", "river", "stone", "cloud", "maple", "tiger", "piano", "lemon", "eagle", "ocean"]


def write(path: Path, rows: list[tuple[str, str, str, str]]) -> Path:
    with duckdb.connect() as con:
        con.execute(
            "CREATE TABLE n (complaint_id VARCHAR, date_received VARCHAR, product VARCHAR, "
            "consumer_complaint_narrative VARCHAR)"
        )
        con.executemany("INSERT INTO n VALUES (?, ?, ?, ?)", rows)
        con.execute(f"COPY n TO '{path}' (FORMAT parquet)")
    return path


def test_splits_follow_dates_and_ignore_old_labels(tmp_path: Path) -> None:
    dates = {
        "2023-08-31": None,
        "2023-09-01": "train",
        "2025-06-30": "train",
        "2025-07-01": "validation",
        "2025-09-30": "validation",
        "2025-10-01": "test",
        "2025-12-31": "test",
        "2026-01-01": "test_2026",
        "2026-08-01": None,
    }
    rows = [
        (str(i), day, "Mortgage", f"{WORDS[i]} is the first word of a complaint about my loan")
        for i, day in enumerate(dates)
    ]
    output = tmp_path / "out.parquet"
    build_dataset(write(tmp_path / "in.parquet", rows), output)
    found = dict(duckdb.sql(f"SELECT CAST(received AS VARCHAR), split FROM '{output}'").fetchall())
    assert found == {day: split for day, split in dates.items() if split}


def test_copied_letters_stay_out_of_the_test_set(tmp_path: Path) -> None:
    rows = [
        ("1", "2024-01-01", "Debt collection", LETTER),
        ("2", "2025-11-01", "Debt collection", LETTER),
        ("3", "2025-11-02", "Debt collection", LETTER.upper().replace("CREDIT", "XXXX CREDIT")),
        ("4", "2025-11-03", "Debt collection", LETTER + "My name is different."),
        ("5", "2025-11-04", "Debt collection", "They call me at work every day about this debt."),
        ("6", "2025-11-05", "Debt collection", "Too short."),
        ("7", "2025-11-06", "Debt collection", ""),
    ]
    output = tmp_path / "out.parquet"
    counts = build_dataset(write(tmp_path / "in.parquet", rows), output)
    assert counts == {"train": 1, "validation": 0, "test": 1, "test_2026": 0}
    assert load_split("test", output)[0] == [rows[4][3]]


def test_only_training_products_are_capped(tmp_path: Path) -> None:
    rows = [
        (f"{split}{i}", day, "Mortgage", f"{word} {split} starts this complaint about a loan")
        for split, day in (("train", "2024-01-01"), ("test", "2025-11-01"))
        for i, word in enumerate(WORDS)
    ]
    counts = build_dataset(
        write(tmp_path / "in.parquet", rows), tmp_path / "out.parquet", max_per_product=4
    )
    assert counts["train"] == 4
    assert counts["test"] == 10


def test_unknown_split_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown split"):
        load_split("tets", tmp_path / "missing.parquet")


def test_match_mix_favors_products_common_in_real_complaints() -> None:
    even = np.array([[0.5, 0.5]])
    adjusted = match_mix(even, ["a", "b"], ["a", "b"] * 50, ["a"] * 90 + ["b"] * 10)
    assert adjusted.sum() == pytest.approx(1)
    assert adjusted[0, 0] == pytest.approx(91 / 102)


def test_macro_f1_exposes_a_model_that_ignores_small_products() -> None:
    result = score(["big"] * 9 + ["small"], ["big"] * 10)
    assert result["accuracy"] == pytest.approx(0.9)
    assert result["macro_f1"] == pytest.approx((18 / 19 + 0) / 2)


def test_hidden_personal_details_are_not_features() -> None:
    vectorizer = make_vectorizer(min_df=1).fit(["XXXX called about my loan XX/XX/2024"])
    assert not [f for f in vectorizer.get_feature_names_out() if "xx" in f]


def test_baseline_learns_and_records_its_run(tmp_path: Path) -> None:
    topics = {"Mortgage": "escrow and home loan servicer", "Credit card": "card annual fee charge"}
    days = ("2024-01-01", "2025-08-01", "2025-11-01", "2026-02-01")
    rows = [
        (f"{p}{d}{w}", d, p, f"{w} {'a' * (k + 1)} my problem is with the {topic}")
        for p, topic in topics.items()
        for k, d in enumerate(days)
        for w in WORDS
    ]
    dataset = tmp_path / "out.parquet"
    build_dataset(write(tmp_path / "in.parquet", rows), dataset)
    model_path = tmp_path / "model.joblib"
    results = train_baseline(dataset, model_path, f"sqlite:///{tmp_path / 'mlflow.db'}", min_df=1)
    assert results["test"]["macro_f1"] == 1
    assert model_path.exists()
