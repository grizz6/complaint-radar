"""Checks for the classifier service, with a tiny model trained on made-up complaints."""

from __future__ import annotations

from collections.abc import Iterator

import joblib
import pytest
from fastapi.testclient import TestClient
from service import MAX_CHARACTERS, create_app
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC

TOPICS = {
    "Mortgage": "the escrow account on my home loan was wrong",
    "Credit card": "the annual fee on my credit card was wrong",
    "Student loan": "the servicer lost my student loan payment again",
}


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    texts = [f"{text} number {i}" for text in TOPICS.values() for i in range(12)]
    products = [product for product in TOPICS for _ in range(12)]
    vectorizer = TfidfVectorizer(ngram_range=(1, 2))
    words = vectorizer.fit_transform(texts)
    model = CalibratedClassifierCV(LinearSVC(), cv=3, ensemble=False).fit(words, products)
    path = tmp_path_factory.mktemp("model") / "svm.joblib"
    joblib.dump({"vectorizer": vectorizer, "model": model}, path)
    with TestClient(create_app(path)) as client:
        yield client


def test_main_address_says_it_is_running(client: TestClient) -> None:
    answer = client.get("/")
    assert answer.status_code == 200
    assert answer.json()["status"] == "running"


@pytest.mark.parametrize("page", ["/docs", "/redoc", "/openapi.json"])
def test_api_pages_are_off(client: TestClient, page: str) -> None:
    assert client.get(page).status_code == 404


def test_ranks_every_product_and_names_its_clues(client: TestClient) -> None:
    answer = client.post(
        "/classify", json={"text": "My home loan escrow account was wrong this year"}
    ).json()
    assert answer["guesses"][0]["product"] == "Mortgage"
    assert {guess["product"] for guess in answer["guesses"]} == set(TOPICS)
    assert sum(guess["chance"] for guess in answer["guesses"]) == pytest.approx(1, abs=0.001)
    chances = [guess["chance"] for guess in answer["guesses"]]
    assert chances == sorted(chances, reverse=True)
    assert any("escrow" in clue for clue in answer["clues"])
    words = [word for clue in answer["clues"] for word in clue.split()]
    assert len(words) == len(set(words))


@pytest.mark.parametrize(
    "text",
    [
        "Too short",
        "1234567890 " * 10,
        "zzzz qqqq " * 10,
        "a" * (MAX_CHARACTERS + 1),
    ],
)
def test_texts_the_model_cannot_read_are_refused(client: TestClient, text: str) -> None:
    assert client.post("/classify", json={"text": text}).status_code == 422


def test_only_the_website_may_call_from_a_browser(client: TestClient) -> None:
    def allowed(origin: str) -> str | None:
        return client.get("/health", headers={"Origin": origin}).headers.get(
            "access-control-allow-origin"
        )

    site = "https://complaint-radar-site.onrender.com"
    assert allowed(site) == site
    assert allowed("https://grizz6.github.io") is None
    assert allowed("https://example.com") is None
