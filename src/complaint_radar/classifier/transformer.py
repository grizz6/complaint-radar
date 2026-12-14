"""Adjust DistilBERT, a ready-made language model, to these complaints.

Training takes hours, so progress is saved every few minutes. Running the command again
continues from the last save and gives the same result as a run without a stop.
"""

from __future__ import annotations

import copy
import hashlib
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from complaint_radar.classifier.dataset import DATASET, load_split
from complaint_radar.classifier.evaluate import score_probabilities
from complaint_radar.classifier.tracking import TRACKING_URI, record_run

log = logging.getLogger(__name__)

# Openly licensed (Apache 2.0), pinned so that results can be repeated.
MODEL = "distilbert/distilbert-base-uncased"
REVISION = "12040accade4e8a0f71eabdb258fecc2e7e948be"
MODEL_DIR = DATASET.parent / "transformer"
# 65% of complaints fit. Reading 512 word pieces needs more memory than an 18 GB laptop can spare.
MAX_TOKENS = 256
BATCH_SIZE = 32
PASSES = 2
LEARNING_RATE = 5e-5
# The learning rate climbs during this share of the steps, then falls steadily to zero.
WARMUP = 0.1
SAVE_EVERY = 500
SEED = 0

Tokenizer = Callable[[Sequence[str]], list[np.ndarray]]
# Given the number of products, return a tokenizer and a network that starts from known weights.
Loader = Callable[[int], tuple[Tokenizer, nn.Module]]


def load_distilbert(outputs: int) -> tuple[Tokenizer, nn.Module]:
    """Download DistilBERT (268 MB, once) and give it an untrained layer for the products."""
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    network = AutoModelForSequenceClassification.from_pretrained(
        MODEL, revision=REVISION, num_labels=outputs
    )

    def tokenize(texts: Sequence[str]) -> list[np.ndarray]:
        tokens: list[np.ndarray] = []
        for start in range(0, len(texts), 10_000):
            chunk = list(texts[start : start + 10_000])
            ids = tokenizer(chunk, truncation=True, max_length=MAX_TOKENS)["input_ids"]
            # Arrays take a small fraction of the memory that Python lists need.
            tokens += [np.array(row, dtype=np.int32) for row in ids]
        return tokens

    return tokenize, network


def make_batches(tokens: Sequence[np.ndarray], seed: int) -> list[np.ndarray]:
    """Shuffle, but keep similar lengths together so little time is spent on padding."""
    rng = np.random.default_rng(seed)
    lengths = np.array([len(row) for row in tokens])
    batches: list[np.ndarray] = []
    order, chunk = rng.permutation(len(tokens)), BATCH_SIZE * 50
    for rows in np.split(order, range(chunk, len(order), chunk)):
        rows = rows[np.argsort(lengths[rows], kind="stable")]
        batches += np.split(rows, range(BATCH_SIZE, len(rows), BATCH_SIZE))
    return [batches[i] for i in rng.permutation(len(batches))]


def pad(rows: Sequence[np.ndarray], device: str) -> dict[str, torch.Tensor]:
    """Fill a batch to one length, in steps of 64 so the graphics chip sees few shapes."""
    width = min(-(-max(len(row) for row in rows) // 64) * 64, MAX_TOKENS)
    ids = np.zeros((len(rows), width), dtype=np.int64)
    mask = np.zeros_like(ids)
    for i, row in enumerate(rows):
        ids[i, : len(row)] = row
        mask[i, : len(row)] = 1
    return {
        "input_ids": torch.from_numpy(ids).to(device),
        "attention_mask": torch.from_numpy(mask).to(device),
    }


def predict(network: nn.Module, tokens: Sequence[np.ndarray], device: str) -> np.ndarray:
    """Return the probability of each product."""
    network = copy.deepcopy(network).eval()
    if device == "mps":
        network = network.half()
    order = np.argsort([len(row) for row in tokens], kind="stable")
    output: np.ndarray | None = None
    with torch.inference_mode():
        for start in range(0, len(order), BATCH_SIZE * 2):
            rows = order[start : start + BATCH_SIZE * 2]
            logits = network(**pad([tokens[i] for i in rows], device)).logits.float().cpu()
            if output is None:
                output = np.zeros((len(tokens), logits.shape[1]))
            output[rows] = torch.softmax(logits.double(), dim=1).numpy()
    if output is None or not np.isfinite(output).all():
        raise ValueError("The network returned no usable probabilities")
    return output


def learning_rate(step: int, steps: int) -> float:
    """Climb to the full rate, then fall steadily to zero."""
    warmup = max(1, int(steps * WARMUP))
    if step < warmup:
        return LEARNING_RATE * (step + 1) / warmup
    return LEARNING_RATE * (steps - step) / max(1, steps - warmup)


def fingerprint(texts: Sequence[str], products: Sequence[str]) -> str:
    """Identify the data and settings, so a save is never continued with different ones."""
    settings = (MODEL, REVISION, MAX_TOKENS, BATCH_SIZE, PASSES, LEARNING_RATE, WARMUP, SEED)
    digest = hashlib.sha256(repr(settings).encode())
    for text, product in zip(texts, products, strict=True):
        digest.update(f"{product}\0{text}\0".encode())
    return digest.hexdigest()


def save(content: dict[str, Any], path: Path) -> None:
    """Write to a second file first, so a stop halfway never damages the last good save."""
    partial = path.with_suffix(".partial")
    torch.save(content, partial)
    partial.replace(path)


def fine_tune(
    network: nn.Module,
    tokens: Sequence[np.ndarray],
    labels: np.ndarray,
    validation_tokens: Sequence[np.ndarray],
    model_dir: Path,
    key: str,
    device: str,
) -> None:
    """Train, saving the weights and validation probabilities after each pass over the data."""
    optimizer = torch.optim.AdamW(network.parameters(), lr=LEARNING_RATE, weight_decay=0.01)
    checkpoint, first = model_dir / "checkpoint.pt", 0
    if checkpoint.exists():
        saved = torch.load(checkpoint, map_location="cpu")
        if saved["key"] == key:
            network.load_state_dict(saved["network"])
            optimizer.load_state_dict(saved["optimizer"])
            first = saved["step"]
            log.info("Continuing from step %s", f"{first:,}")
        del saved

    per_pass = -(-len(tokens) // BATCH_SIZE)
    steps = per_pass * PASSES
    loss_function = nn.CrossEntropyLoss()
    batches: list[np.ndarray] = []
    total_loss = torch.zeros((), device=device)
    for step in range(first, steps):
        number, position = divmod(step, per_pass)
        if not batches or position == 0:
            batches = make_batches(tokens, SEED + number)
        rows = batches[position]
        for group in optimizer.param_groups:
            group["lr"] = learning_rate(step, steps)
        # A fresh seed for each step makes a continued run repeat the same random choices.
        torch.manual_seed(SEED + step)
        network.train()
        logits = network(**pad([tokens[i] for i in rows], device)).logits
        loss = loss_function(logits, torch.from_numpy(labels[rows]).to(device))
        loss.backward()
        nn.utils.clip_grad_norm_(network.parameters(), 1.0)
        optimizer.step()
        optimizer.zero_grad()
        total_loss += loss.detach()

        done = step + 1
        if done % 100 == 0:
            average = total_loss.item() / min(100, done - first)
            if not np.isfinite(average):
                raise ValueError(f"Training failed at step {done}: the loss is not a number")
            log.info("step %s of %s: loss %.3f", f"{done:,}", f"{steps:,}", average)
            total_loss.zero_()
        if done % per_pass == 0:
            probabilities = predict(network, validation_tokens, device)
            np.save(model_dir / f"validation_{number + 1}.npy", probabilities)
            save({"network": network.state_dict()}, model_dir / f"pass_{number + 1}.pt")
            log.info("Finished pass %s of %s", number + 1, PASSES)
        if done % SAVE_EVERY == 0 or done % per_pass == 0:
            save(
                {
                    "key": key,
                    "step": done,
                    "network": network.state_dict(),
                    "optimizer": optimizer.state_dict(),
                },
                checkpoint,
            )


def train_transformer(
    dataset: Path = DATASET,
    model_dir: Path = MODEL_DIR,
    tracking_uri: str = TRACKING_URI,
    loader: Loader = load_distilbert,
    device: str | None = None,
) -> dict[str, Any]:
    """Choose the version on the validation set, then score it on each test set."""
    device = device or ("mps" if torch.backends.mps.is_available() else "cpu")
    model_dir.mkdir(parents=True, exist_ok=True)
    texts, products = load_split("train", dataset)
    validation_texts, validation_products = load_split("validation", dataset)
    classes, labels = np.unique(products, return_inverse=True)
    torch.manual_seed(SEED)
    tokenize, network = loader(len(classes))
    network = network.to(device)
    fine_tune(
        network,
        tokenize(texts),
        labels,
        tokenize(validation_texts),
        model_dir,
        fingerprint(texts, products),
        device,
    )

    best: dict[str, Any] = {"f1": -1.0}
    validation_scores: dict[str, float] = {}
    for number in range(1, PASSES + 1):
        probabilities = np.load(model_dir / f"validation_{number}.npy")
        for mix in (False, True):
            expected = validation_products if mix else None
            f1 = score_probabilities(
                probabilities, validation_products, classes, products, expected
            )["macro_f1"]
            validation_scores[f"pass {number}, {'matched' if mix else 'plain'}"] = f1
            log.info("pass %s, matched mix=%s: %.4f", number, mix, f1)
            if f1 > best["f1"]:
                best = {"f1": f1, "pass": number, "mix": mix}

    weights = torch.load(model_dir / f"pass_{best['pass']}.pt", map_location="cpu")["network"]
    network.load_state_dict(weights)
    results: dict[str, Any] = {
        "settings": {
            "model": "distilbert",
            "max_tokens": MAX_TOKENS,
            "batch_size": BATCH_SIZE,
            "learning_rate": LEARNING_RATE,
            "passes": best["pass"],
            "matched_mix": best["mix"],
            "weights": sum(p.numel() for p in network.parameters()),
        },
        "validation_macro_f1": best["f1"],
        "validation_scores": validation_scores,
    }
    for split in ("test", "test_2026"):
        split_texts, actual = load_split(split, dataset)
        probabilities = predict(network, tokenize(split_texts), device)
        np.save(model_dir / f"{split}.npy", probabilities)
        # Both versions are reported, but only the validation set decides which one is used.
        versions = {
            mix: score_probabilities(
                probabilities, actual, classes, products, validation_products if mix else None
            )
            for mix in (False, True)
        }
        results[split] = versions[best["mix"]]
        results[f"{split}_other_mix"] = versions[not best["mix"]]

    save(
        {"weights": weights, "classes": classes.tolist(), "matched_mix": best["mix"]},
        model_dir / "model.pt",
    )
    record_run("distilbert", results, model_dir.parent / "mlruns", tracking_uri)
    return results
