"""A small web service that predicts which product a complaint is about.

Texts are read, answered and forgotten: nothing a visitor types is saved or logged.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import joblib
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, StringConstraints

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = ROOT / "data" / "processed" / "classifier" / "svm.joblib"
# Only the website may call the service from a browser.
WEBSITES = [
    "https://complaint-radar-site.onrender.com",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
# The model learned from texts of at least 30 letters.
MIN_LETTERS, MAX_CHARACTERS = 30, 5_000
CLUES = 5


class Complaint(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_CHARACTERS)]


class Guess(BaseModel):
    product: str
    chance: float


class Answer(BaseModel):
    guesses: list[Guess]
    clues: list[str]


class Classifier:
    """The trained word scores and SVM, opened once when the service starts."""

    def __init__(self, path: Path) -> None:
        saved = joblib.load(path)
        self.vectorizer, self.model = saved["vectorizer"], saved["model"]
        self.terms = self.vectorizer.get_feature_names_out()
        # One SVM does the sorting; a second step turns its scores into chances.
        self.weights = self.model.calibrated_classifiers_[0].estimator.coef_

    def classify(self, text: str) -> Answer | None:
        """Rank every product, or return nothing if the model knows none of the words."""
        words = self.vectorizer.transform([text])
        if words.nnz == 0:
            return None
        chances = self.model.predict_proba(words)[0]
        order = np.argsort(-chances)
        return Answer(
            guesses=[
                Guess(product=str(self.model.classes_[i]), chance=round(float(chances[i]), 4))
                for i in order
            ],
            clues=self._clues(words, int(order[0])),
        )

    def _clues(self, words: Any, product: int) -> list[str]:
        """The words and two-word phrases that point most strongly to the first guess."""
        pull = words.data * self.weights[product, words.indices]
        clues: list[str] = []
        for i in np.argsort(-pull):
            term = str(self.terms[words.indices[i]])
            if pull[i] <= 0 or len(clues) == CLUES:
                break
            # "card" adds nothing next to "credit card".
            if not any(set(term.split()) & set(clue.split()) for clue in clues):
                clues.append(term)
        return clues


def create_app(model_path: Path | None = None) -> FastAPI:
    path = model_path or Path(os.environ.get("MODEL_PATH", DEFAULT_MODEL))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.classifier = Classifier(path)
        yield

    # Visitors use the website, so the automatic API pages stay off.
    app = FastAPI(
        title="Complaint Radar classifier",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=WEBSITES,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/")
    def home() -> dict[str, str]:
        return {
            "service": "Complaint Radar classifier",
            "status": "running",
            "website": "https://complaint-radar-site.onrender.com/#/classify",
        }

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ready"}

    @app.post("/classify")
    def classify(complaint: Complaint) -> Answer:
        if sum(character.isalpha() for character in complaint.text) < MIN_LETTERS:
            raise HTTPException(422, f"Write at least {MIN_LETTERS} letters.")
        answer = app.state.classifier.classify(complaint.text)
        if answer is None:
            raise HTTPException(
                422, "None of these words are known. Write the complaint in English."
            )
        return answer

    return app


app = create_app()
