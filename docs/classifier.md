# Complaint classifier

A model reads the text of a complaint and predicts which of the CFPB's 11 products it is about. A bank could use
it to send a complaint to the right team. Two models were compared on the same tests, and the project uses the
simple one: it scores slightly higher, trains in minutes and its decisions are easy to explain.

## Results

| Model | Main test: macro F1 | Main test: accuracy | 2026 test: macro F1 | 2026 test: accuracy |
|---|---|---|---|---|
| Always guess the most common product | 0.055 | 43.0% | 0.038 | 26.2% |
| **Word weights and logistic regression** | **0.713** | **81.4%** | **0.666** | **74.5%** |
| Small neural network on ready-made text embeddings | 0.707 | 81.5% | 0.656 | 73.7% |

**Macro F1** is the main score. It gives all 11 products equal weight, so a model cannot look good by ignoring the
rare ones. Accuracy alone can mislead: always guessing credit reporting is right 43% of the time and useless.

## How the test was kept fair

| Risk in the data | What was done |
|---|---|
| 36% of the 3.85 million published texts repeat another one; a single letter appears 31,657 times | Only the first complaint with a given text, or a given first 100 letters, is kept |
| Product names changed in August 2023 | Only complaints from September 2023 on are used |
| Real use means predicting future complaints | The model learns from older complaints and is tested on newer ones |
| Credit reporting dwarfs every other product | Training uses at most 30,000 complaints per product; the tests keep the real mix |
| Settings can be tuned until the test looks good | Settings are chosen on a separate validation set; the tests only report |

After removing copies, fewer than 1% of 3,000 sampled test complaints closely matched a training complaint
(similarity above 0.8).

| Set | Complaints received | Rows |
|---|---|---|
| Training | Sep 2023 to Jun 2025 | 225,016 |
| Validation | Jul to Sep 2025 | 110,019 |
| Main test | Oct to Dec 2025 | 89,058 |
| 2026 test | Jan to Jul 2026 | 104,212 |

The 2026 test is separate because almost no credit reporting texts were published from January 2026, although
more than 440,000 of those complaints still arrived each month. It shows how a model copes when its input changes.

## A near tie in the settings

Two versions of the baseline were almost level on the validation set. The chosen one shifts its predictions toward
the product mix seen in validation (macro F1 0.6982). The other does not (0.6979). The second one turned out
better on both tests:

| Version | Validation | Main test | 2026 test |
|---|---|---|---|
| Chosen: lighter penalty (0.3), adjusted to the 2025 mix | 0.6982 | 0.713 | 0.666 |
| Runner-up: penalty 1.0, no adjustment | 0.6979 | 0.723 | 0.707 |

The chosen version stays, because picking a winner by its test score would make the test meaningless. The gap shows
that assuming the 2025 mix backfires when the mix changes. To be convincing, a neural network should have
beaten the higher figures, 0.723 and 0.707.

## What the neural network does

A ready-made language model (`bge-small-en-v1.5`, free and openly licensed) turns each complaint into 384 numbers
that capture its meaning. A small network with 101,387 weights then learns which numbers point to which product.
It trains on the same complaints as the baseline, and its settings are chosen on the same validation set. Because
training starts from random weights, every setting is trained three times and the scores are averages.

**It did not beat the baseline.** It is slightly behind on macro F1 in both tests and level on accuracy in the main
test. The three trainings ranged from 0.703 to 0.712 on the main test, against 0.713 for the baseline, so the gap is
small but points the same way in 2026 (0.650 to 0.662, against 0.666).

Like the baseline, the chosen version is adjusted to the 2025 product mix, and that costs it in 2026. Without the
adjustment, the first of the three networks scores 0.715 and 0.699. That is still below the unadjusted baseline
(0.723 and 0.707).

Likely reasons, which have not been tested separately:

- The product is often named outright. Words such as "escrow" or "mohela" settle the question, and the baseline sees
  each of them directly, while 384 numbers have to summarize the whole text.
- The language model was trained on general text and was not adjusted to complaints.
- It reads the first 512 word pieces. In a sample, 14% of complaints were longer.

It is also the costlier option: turning 528,305 complaints into numbers took over 40 minutes on a laptop.

## What the baseline does

It scores words and two-word phrases by how strongly they point to each product, then adds up the evidence. It has
300,000 such features and trains on a laptop in minutes. Its strongest clues are easy to read: "escrow" for
mortgages, "zelle" for money transfers, "mohela" for student loans.

## Scores by product

| Product | Main test: F1 | 2026 test: F1 | Complaints in main test |
|---|---|---|---|
| Mortgage | 0.89 | 0.92 | 3,447 |
| Credit reporting | 0.88 | 0.21 | 38,259 |
| Checking or savings account | 0.80 | 0.79 | 10,157 |
| Credit card | 0.77 | 0.80 | 9,458 |
| Student loan | 0.77 | 0.83 | 1,659 |
| Vehicle loan or lease | 0.76 | 0.80 | 2,919 |
| Debt collection | 0.75 | 0.81 | 14,718 |
| Money transfer or virtual currency | 0.71 | 0.70 | 5,018 |
| Payday, title or personal loan | 0.62 | 0.62 | 2,039 |
| Prepaid card | 0.61 | 0.53 | 866 |
| Debt or credit management | 0.28 | 0.32 | 518 |

Credit reporting falls to 0.21 in 2026 because the product became rare, not because the model stopped recognizing
it: it still finds 93% of those complaints. With only 1,816 left, the complaints wrongly given that label now
outnumber the right ones.

## What the baseline gets wrong

- **Products that overlap.** The most common mix-up is credit reporting against debt collection. A complaint about a
  wrong debt on a credit report fits both, and the customer picked one. The right product is among the model's first
  two choices 93.5% of the time.
- **Rare products.** It finds only 17% of debt or credit management complaints. The category has 3,144 training
  examples and shares its vocabulary with debt collection.
- **Its confidence is informative.** When it is at least 90% sure (46% of the main test) it is right 94% of the time.
  Below 50% it is right 50% of the time, so those complaints should go to a person.

## Limits

- A larger language model trained on these complaints (DistilBERT) was started but stopped early, so it has no
  result. It might score higher; it would also take over three hours to train on a laptop.
- The label is the product the customer chose on the form. Some labels are debatable, so no model can reach 100%.
- Only customers who agreed to publish their text are included, and the CFPB stopped publishing texts in August 2026.

## Reproducing it

```bash
uv run complaint-radar classifier-data
uv run complaint-radar classifier-baseline
uv run complaint-radar classifier-embed      # downloads a 134 MB language model
uv run complaint-radar classifier-network
```

Each run's settings and scores are recorded with MLflow in `data/mlflow.db`.
