"""Turn complaint texts into numbers that capture their meaning, with a ready-made model."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from complaint_radar.classifier.dataset import DATASET, SPLITS, load_split

log = logging.getLogger(__name__)

# A small, openly licensed (MIT) English model, pinned so that results can be repeated.
MODEL = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
MAX_TOKENS = 512
BATCH_SIZE = 64
EMBEDDINGS_DIR = DATASET.parent / "embeddings"

Encoder = Callable[[Sequence[str]], np.ndarray]


def fingerprint(texts: Sequence[str]) -> str:
    """Identify a list of texts, so saved numbers are never paired with the wrong ones."""
    digest = hashlib.sha256(f"{MODEL}@{REVISION}:{MAX_TOKENS}".encode())
    for text in texts:
        digest.update(text.encode())
        digest.update(b"\0")
    return digest.hexdigest()


def make_encoder() -> Encoder:
    """Load the language model on the Mac's graphics chip, or the processor if there is none."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    model = AutoModel.from_pretrained(MODEL, revision=REVISION).eval().to(device)
    if device == "mps":
        model = model.half()

    def encode(texts: Sequence[str]) -> np.ndarray:
        # Similar lengths go together, so little time is spent on padding.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        output = np.zeros((len(texts), model.config.hidden_size), dtype=np.float16)
        for start in range(0, len(order), BATCH_SIZE):
            rows = order[start : start + BATCH_SIZE]
            batch = tokenizer(
                [texts[i] for i in rows],
                truncation=True,
                max_length=MAX_TOKENS,
                padding=True,
                return_tensors="pt",
            ).to(device)
            with torch.inference_mode():
                # This model keeps the meaning of the whole text in its first position.
                vectors = model(**batch).last_hidden_state[:, 0].float()
                vectors = torch.nn.functional.normalize(vectors, dim=1)
            output[rows] = vectors.cpu().numpy()
        return output

    return encode


def embed_splits(
    dataset: Path = DATASET, output_dir: Path = EMBEDDINGS_DIR, encoder: Encoder | None = None
) -> None:
    """Save the numbers for every split, skipping splits that are already up to date."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        texts, _ = load_split(split, dataset)
        path, key = output_dir / f"{split}.npz", fingerprint(texts)
        if path.exists() and str(np.load(path)["key"]) == key:
            log.info("%s: already up to date", split)
            continue
        encoder = encoder or make_encoder()
        np.savez(path, vectors=encoder(texts), key=key)
        log.info("%s: %s complaints embedded", split, f"{len(texts):,}")


def load_embedded(
    split: str, dataset: Path = DATASET, embeddings_dir: Path = EMBEDDINGS_DIR
) -> tuple[np.ndarray, list[str]]:
    """Return the numbers and products of one split."""
    texts, products = load_split(split, dataset)
    saved = np.load(embeddings_dir / f"{split}.npz")
    if str(saved["key"]) != fingerprint(texts):
        raise ValueError(f"The saved numbers for {split!r} are out of date; run embed again")
    return saved["vectors"].astype(np.float32), products
