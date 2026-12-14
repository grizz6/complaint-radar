"""A small neural network that reads the numbers made by embed.py."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from complaint_radar.classifier.dataset import DATASET
from complaint_radar.classifier.embed import EMBEDDINGS_DIR, load_embedded
from complaint_radar.classifier.evaluate import match_mix, score
from complaint_radar.classifier.tracking import TRACKING_URI, record_run

log = logging.getLogger(__name__)

MODEL_PATH = DATASET.parent / "network.pt"
HIDDEN = 256
BATCH_SIZE = 512
MAX_EPOCHS = 40
# Stop when this many passes over the training data bring no improvement.
PATIENCE = 5
DROPOUTS = (0.1, 0.3)
LEARNING_RATES = (1e-3, 3e-4)
# Training starts from random weights, so each setting is tried with several starting points.
SEEDS = (0, 1, 2)


def make_network(inputs: int, outputs: int, dropout: float) -> nn.Sequential:
    """One hidden layer between the numbers and the products."""
    return nn.Sequential(
        nn.Linear(inputs, HIDDEN), nn.ReLU(), nn.Dropout(dropout), nn.Linear(HIDDEN, outputs)
    )


def scale(vectors: np.ndarray) -> torch.Tensor:
    """Bring the numbers to a typical size of 1, which networks learn from more easily."""
    return torch.from_numpy(vectors * np.sqrt(vectors.shape[1]).astype(np.float32))


def predict(network: nn.Module, x: torch.Tensor) -> np.ndarray:
    """Return the probability of each product."""
    network.eval()
    with torch.inference_mode():
        return torch.softmax(network(x).double(), dim=1).numpy()


def fit(
    x: torch.Tensor,
    labels: torch.Tensor,
    validation_x: torch.Tensor,
    validation_products: Sequence[str],
    classes: np.ndarray,
    dropout: float,
    learning_rate: float,
    seed: int,
) -> tuple[nn.Module, float]:
    """Train one network and keep the version that did best on the validation set."""
    torch.manual_seed(seed)
    network = make_network(x.shape[1], len(classes), dropout)
    optimizer = torch.optim.AdamW(network.parameters(), lr=learning_rate, weight_decay=0.01)
    loss_function = nn.CrossEntropyLoss()
    best_f1, best_weights, waited = -1.0, network.state_dict(), 0
    for _ in range(MAX_EPOCHS):
        network.train()
        for rows in torch.randperm(len(x)).split(BATCH_SIZE):
            optimizer.zero_grad()
            loss_function(network(x[rows]), labels[rows]).backward()
            optimizer.step()
        guesses = classes[predict(network, validation_x).argmax(axis=1)]
        f1 = score(validation_products, guesses)["macro_f1"]
        if f1 > best_f1:
            best_f1, waited = f1, 0
            best_weights = {k: v.clone() for k, v in network.state_dict().items()}
        else:
            waited += 1
            if waited == PATIENCE:
                break
    network.load_state_dict(best_weights)
    return network, best_f1


def train_network(
    dataset: Path = DATASET,
    embeddings_dir: Path = EMBEDDINGS_DIR,
    model_path: Path = MODEL_PATH,
    tracking_uri: str = TRACKING_URI,
) -> dict[str, Any]:
    """Choose settings on the validation set, then score once on each test set."""
    vectors, products = load_embedded("train", dataset, embeddings_dir)
    validation_vectors, validation_products = load_embedded("validation", dataset, embeddings_dir)
    classes, codes = np.unique(products, return_inverse=True)
    x, labels, validation_x = scale(vectors), torch.from_numpy(codes), scale(validation_vectors)

    best: dict[str, Any] = {"f1": -1.0}
    for dropout, rate in product(DROPOUTS, LEARNING_RATES):
        runs = [
            fit(x, labels, validation_x, validation_products, classes, dropout, rate, seed)
            for seed in SEEDS
        ]
        networks = [network for network, _ in runs]
        plain = float(np.mean([f1 for _, f1 in runs]))
        matched = float(
            np.mean(
                [
                    evaluate(
                        n, validation_x, validation_products, classes, products, validation_products
                    )["macro_f1"]
                    for n in networks
                ]
            )
        )
        for use_mix, f1 in ((False, plain), (True, matched)):
            log.info("dropout=%s, rate=%s, matched mix=%s: %.4f", dropout, rate, use_mix, f1)
            if f1 > best["f1"]:
                best = {
                    "f1": f1,
                    "dropout": dropout,
                    "rate": rate,
                    "mix": use_mix,
                    "networks": networks,
                }

    results: dict[str, Any] = {
        "settings": {
            "model": "embedding_network",
            "dropout": best["dropout"],
            "learning_rate": best["rate"],
            "matched_mix": best["mix"],
            "weights": sum(p.numel() for p in best["networks"][0].parameters()),
            "seeds": len(SEEDS),
        },
        "validation_macro_f1": best["f1"],
    }
    for split in ("test", "test_2026"):
        split_vectors, actual = load_embedded(split, dataset, embeddings_dir)
        expected = validation_products if best["mix"] else None
        scores = [
            evaluate(n, scale(split_vectors), actual, classes, products, expected)
            for n in best["networks"]
        ]
        # The saved network is the first one; the average shows what to expect from any of them.
        results[split] = {
            **scores[0],
            "macro_f1": float(np.mean([s["macro_f1"] for s in scores])),
            "accuracy": float(np.mean([s["accuracy"] for s in scores])),
            "macro_f1_by_seed": [s["macro_f1"] for s in scores],
        }

    torch.save(
        {
            "weights": best["networks"][0].state_dict(),
            "classes": classes.tolist(),
            "dropout": best["dropout"],
        },
        model_path,
    )
    record_run("embedding_network", results, model_path.parent / "mlruns", tracking_uri)
    return results


def evaluate(
    network: nn.Module,
    x: torch.Tensor,
    actual: Sequence[str],
    classes: np.ndarray,
    trained_on: Sequence[str],
    expected: Sequence[str] | None,
) -> dict[str, Any]:
    """Score one network, adjusting to an expected product mix if one is given."""
    probabilities = predict(network, x)
    if expected is not None:
        probabilities = match_mix(probabilities, classes, trained_on, expected)
    return score(actual, classes[probabilities.argmax(axis=1)])
