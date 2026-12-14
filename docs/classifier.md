# Complaint classifier

A model reads the text of a complaint and predicts which of the CFPB's 11 products it is about. A bank could use
it to send a complaint to the right team. Five models were compared on the same complaints. The project uses a
**linear support vector machine (SVM)**: it leads on the main score, trains in minutes and is easy to explain.

## Results

| Model | Validation: macro F1 | Main test: macro F1 | Main test: accuracy | 2026 test: macro F1 | 2026 test: accuracy |
|---|---|---|---|---|---|
| Always guess the most common product | | 0.055 | 43.0% | 0.038 | 26.2% |
| **Linear SVM on word weights (final)** | **0.700** | **0.726** | **80.9%** | **0.723** | **80.0%** |
| Logistic regression on word weights (baseline) | 0.697 | 0.722 | 81.3% | 0.706 | 79.3% |
| Small neural network on text embeddings | 0.693 | 0.707 | 81.5% | 0.656 | 73.7% |
| Gradient boosting on text embeddings | 0.654 | 0.664 | 79.3% | 0.616 | 70.9% |
| Naive Bayes on word weights | 0.643 | 0.673 | 78.7% | 0.631 | 71.7% |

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

## Why the SVM

- **Its lead over the baseline is small.** On the validation set and the main test the gap is about 0.003, close to
  what chance alone could produce. On the 2026 test it is 0.017 (95% range 0.014 to 0.020), which is a real difference.
- **It is fast and repeatable.** Each setting trains in about a minute, and repeated runs gave identical scores.
- **It makes no assumption about the product mix.** The neural network, gradient boosting and Naive Bayes did best on
  validation when adjusted to the 2025 mix of products, and all three then dropped in 2026 when the mix changed.

An SVM does not say how sure it is, so a second step turns its scores into probabilities.

One caution: the SVM was tried, and the adjustment left out of it, after the test results of the earlier models were
known. In a trial, adjusting it would have scored slightly higher on validation (0.704 against 0.700) and lower on both
tests. Its settings were still chosen on validation, but the tests are no longer completely fresh evidence for it.

## A correction to the baseline

The first version of this report gave the baseline 0.713 and 0.666. That training run had stopped slightly too early:
the order in which the data was stored changed the rounding, and the stopping rule was loose. With strict training, a
different version wins on validation (no adjustment, 0.6969 against 0.6965), and the baseline scores 0.722 and 0.706.
The two versions are nearly tied on validation, so a tiny change was enough to swap them.

## What the neural network does

A ready-made language model (`bge-small-en-v1.5`, free and openly licensed) turns each complaint into 384 numbers
that capture its meaning. A small network with 101,387 weights then learns which numbers point to which product.
It trains on the same complaints as the baseline, and its settings are chosen on the same validation set. Because
training starts from random weights, every setting is trained three times and the scores are averages.

**It did not beat the baseline.** The three trainings ranged from 0.703 to 0.712 on the main test, against 0.722 for
the baseline, and from 0.650 to 0.662 in 2026, against 0.706. Part of the 2026 gap comes from adjusting to the 2025
mix: without it, the first of the three networks scores 0.715 and 0.699, still below the baseline.

Likely reasons, which have not been tested separately:

- The product is often named outright. Words such as "escrow" or "mohela" settle the question, and the baseline sees
  each of them directly, while 384 numbers have to summarize the whole text.
- The language model was trained on general text and was not adjusted to complaints.
- It reads the first 512 word pieces. In a sample, 14% of complaints were longer.

It is also the costlier option: turning 528,305 complaints into numbers took over 40 minutes on a laptop.

## What the final model does

It scores words and two-word phrases by how strongly they point to each product, then adds up the evidence. It has
300,000 such features. The baseline works the same way; the SVM differs in learning mostly from the borderline
complaints. Its strongest clues are easy to read: "escrow" for mortgages, "coinbase" and "zelle" for money transfers,
"mohela" for student loans. The saved model is 29 MB.

## Scores by product

| Product | Main test: F1 | 2026 test: F1 | Complaints in main test |
|---|---|---|---|
| Mortgage | 0.89 | 0.94 | 3,447 |
| Credit reporting | 0.87 | 0.35 | 38,259 |
| Checking or savings account | 0.79 | 0.79 | 10,157 |
| Student loan | 0.78 | 0.91 | 1,659 |
| Credit card | 0.77 | 0.83 | 9,458 |
| Debt collection | 0.77 | 0.86 | 14,718 |
| Vehicle loan or lease | 0.76 | 0.85 | 2,919 |
| Money transfer or virtual currency | 0.72 | 0.71 | 5,018 |
| Payday, title or personal loan | 0.64 | 0.68 | 2,039 |
| Prepaid card | 0.63 | 0.58 | 866 |
| Debt or credit management | 0.37 | 0.44 | 518 |

Credit reporting falls to 0.35 in 2026 because the product became rare, not because the model stopped recognizing
it: it still finds 84% of those complaints, the same as before. With only 1,816 left, the complaints wrongly given
that label now outnumber the right ones.

## What the final model gets wrong

- **Products that overlap.** The most common mix-up is credit reporting against debt collection, 28% of all errors in
  the main test. A complaint about a wrong debt on a credit report fits both, and the customer picked one. The right
  product is among the model's first two choices 93.0% of the time.
- **Rare products.** It finds only 27% of debt or credit management complaints. The category has 3,144 training
  examples and shares its vocabulary with debt collection.
- **Its confidence is informative.** The surer it is, the more often it is right, so unsure complaints can go to a
  person. The website shows visitors this table in words:

| How sure the model is | Share of the main test | How often it was right |
|---|---|---|
| 90% or more | 33% | 95% |
| 70% to 90% | 39% | 85% |
| 50% to 70% | 19% | 65% |
| Under 50% | 10% | 46% |

## Limits

- A larger language model trained on these complaints (DistilBERT) was started but stopped early, so it has no
  result. It might score higher; it would also take over three hours to train on a laptop.
- The label is the product the customer chose on the form. Some labels are debatable, so no model can reach 100%.
- Only customers who agreed to publish their text are included, and the CFPB stopped publishing texts in August 2026.

## Reproducing it

```bash
uv run complaint-radar classifier-data
uv run complaint-radar classifier-svm           # the final model
uv run complaint-radar classifier-baseline      # about 20 minutes
uv run complaint-radar classifier-embed         # downloads a 134 MB language model
uv run complaint-radar classifier-network
uv run complaint-radar classifier-alternatives  # Naive Bayes and gradient boosting
```

Each run's settings and scores are recorded with MLflow in `data/mlflow.db`.
