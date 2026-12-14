# Unusual jumps in complaints

Every month, each of the 29 companies is checked for far more complaints than usual. The check is one SQL table,
`mart_company_jumps`, with no machine learning, so every flag can be explained in a sentence.

## The rule

| Step | Choice | Why |
|---|---|---|
| Expected complaints | The middle value of the previous three months | One odd month cannot distort it |
| Jump | At least 1.5 times the expected number **and** at least 50 more | A large share alone flags small companies; a large number alone flags big ones |
| Too small to judge | Fewer than 20 expected | Small random changes look large |
| Left out | Credit reporting complaints | They dominate the counts and are driven by waves of template letters |

## How well it works

There is no official list of real jumps to compare with. Instead, every ordinary past month was multiplied by a known
size, to see whether the rule would notice. The rule was chosen using 2017 to 2022; the later months are the check.

| | 2017 to 2022 | 2023 to October 2026 |
|---|---|---|
| Months checked | 1,845 | 1,317 |
| Usual gap between expected and actual | 10.9% | 9.3% |
| The same gap when using last year's month instead | 19.3% | 27.1% |
| Months flagged as a jump | 38 (2.1%) | 28 (2.1%) |
| Made-up jumps caught: complaints at 1.5 times | 38% | 54% |
| Made-up jumps caught: complaints doubled | 80% | 95% |
| Made-up jumps caught: complaints tripled | 95% | 99.5% |

It reliably catches a doubling and often misses smaller rises. That is deliberate: a lower limit would flag many more
ordinary months. The 97 jumps found since 2012 match a separate calculation exactly.

## The largest recent jumps

| Company and month | Complaints | Expected | What the published texts are about |
|---|---|---|---|
| Navy Federal, January 2025 | 7,930 | 588 | Overdraft fees. 64% of the texts open with the same words, so most come from a shared letter |
| Capital One, January 2025 | 6,797 | 1,449 | Mostly mid-January: missing direct deposits during technical problems, and savings account rates |
| Wells Fargo, January 2023 | 5,367 | 705 | Fees and accounts, nearly all individually written |
| Nelnet, March 2025 | 972 | 360 | Includes worries about who had accessed student loan data |

Two of them followed enforcement news. The CFPB announced a
[$3.7 billion order against Wells Fargo](https://www.consumerfinance.gov/enforcement/actions/wells-fargo-bank-na-2022/)
on December 20, 2022, and an
[overdraft fee order against Navy Federal](https://www.consumerfinance.gov/enforcement/actions/navy-federal-credit-union-overdraft-2024/)
on November 7, 2024, a month when Navy Federal's complaints also jumped. The CFPB ended the Navy Federal order in July 2025.
The timing fits, but it does not prove that the news caused the complaints.

## Reading a jump with care

- **A jump means more complaints, not proven harm.** News coverage or a shared letter can cause one.
- **Check the other companies.** In January 2025, 8 of the 29 jumped together, which points to a wider cause. The
  table counts the companies that jumped in the same month.
- **A lasting rise is flagged only at first.** After two or three months the higher level becomes the expected one.
- **Results come late.** A month is judged 30 days after it ends, because complaints keep arriving for weeks.
- **2012 is unreliable.** Many companies jumped together in the first months of the data, while it was still filling up.

## Reproducing it

```bash
cd dbt && uv run dbt build --profiles-dir . && cd ..
uv run complaint-radar jump-backtest
```
