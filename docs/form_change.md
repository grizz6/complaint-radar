# Did the new complaint form change the numbers?

On August 25, 2023, the CFPB replaced the product list on its complaint form. This project maps the old names to the
new ones, but a mapping only fixes names. If the new form also led people to pick different products, long-term trends
would show a jump that has nothing to do with banks.

**Question:** after mapping, did any product's complaints jump when the form changed?

## Answer

**Yes, clearly for one product.** Complaints about debt or credit management dropped by about 62% (95% range 49% to
71%) compared with their trend. For most products no effect could be told apart from ordinary ups and downs.

![Weekly debt or credit management complaints with the model before and after the form change](images/form_change_debt_management.png)

| Product | Jump | 95% range | Larger than fake dates | Verdict |
|---|---|---|---|---|
| Debt or credit management | -62% | -71% to -49% | 100% of them | **Affected** |
| Vehicle loan or lease | -26% | -40% to -9% | 98% | Passes the rules, but unexplained |
| Student loan | +84% | +8% to +211% | 100% | Ruled out: payments restarted |
| Prepaid card | +44% | +17% to +77% | 50% | Not shown |
| Checking or savings account | -19% | -34% to -2% | 100% | Not shown |
| Credit reporting | -18% | -28% to -7% | 39% | Not shown |
| Debt collection | -7% | -18% to +7% | 36% | Not shown |
| Payday, title or personal loan | -6% | -16% to +5% | 30% | Not shown |
| Credit card | +5% | -7% to +18% | 18% | Not shown |
| Mortgage | -4% | -18% to +13% | 32% | Not shown |
| Money transfer or virtual currency | -2% | -12% to +11% | 2% | Not shown |

"Not shown" does not mean "no effect". It means an effect, if there is one, is too small to separate from normal swings.

## Why debt or credit management dropped

The [CFPB's list of changes](https://files.consumerfinance.gov/f/documents/cfpb_consumer_complaint_form_product_issue_options_August_2023_FINAL.pdf)
gives a likely reason. "Credit repair services" used to sit in the same menu as credit reporting. The new form moved it,
with "Debt settlement", to a new product of its own.

| Complaints in the year before and after | Before | After |
|---|---|---|
| Credit repair services | 2,060 | 574 |
| of which against Experian, Equifax or TransUnion | 1,087 | 144 |
| Debt settlement | 218 | 1,105 |

Over half of the old credit repair complaints were about the three credit bureaus, which are not credit repair
companies. Many people with a credit report problem had probably picked the wrong option because it was next to the
right one. Debt settlement, now easier to find, grew fivefold. This breakdown was made after seeing the result, so it
explains the drop but is not separate proof.

## Why the standard method was not enough

![Estimated jump for each product against the usual range on dates when nothing changed](images/form_change_all_products.png)

The usual 95% range should raise a false alarm on about 5% of dates when nothing happened. On this data it did so on
11% to 55% of the fake dates, depending on the product. Complaint counts swing with news, scams and shared letters,
and a smooth trend cannot follow that. Without the fake dates, prepaid cards and credit reporting would have looked
like clear effects.

## What to keep in mind

- **Vehicle loans are a weak result.** The drop shrinks to 13% to 15% in the other windows, and simple monthly averages
  barely moved (957 before, 984 after). One lender, Westlake, had a surge just before the change, but removing it does
  not explain the drop. With 11 products, one passing the fake-date rule by luck would not be surprising.
- **The size of the main effect depends on the method.** The model gives 60% to 68% across the three windows. Simple
  monthly averages give 43%, because they ignore that complaints were rising before the change.
- **The fake dates overlap and include the pandemic,** which makes the test stricter than a calm period would.
- **The method shows timing, not proof.** Anything else that happened in the same week would look the same.

## What this means for the project

- **Company rankings are not affected.** They compare November 2024 onward, all on the new form.
- **Do not compare debt or credit management across August 2023.** The mapping fixes the name, not the change in what
  people chose.

## Rules, set before estimating

These were committed before any model was run. Simple monthly averages around the change had already been looked at, and
they showed large moves for prepaid cards, debt or credit management, credit cards and student loans.

| Choice | Rule |
|---|---|
| Data | Weekly complaints for each of the 11 mapped products, in weeks that start on the day of the change |
| Window | 104 weeks before and 52 weeks after |
| Model | Interrupted time series: Poisson regression with a trend, a yearly pattern, a jump at the change and a new trend after it |
| Uncertainty | 95% ranges that allow for neighboring weeks being alike (Newey-West, 8 weeks) |
| Many products | Holm correction, because testing 11 products makes a false alarm likely |
| Fake dates | The same model on every fourth week from May 2019 to August 2022, when the form did not change |
| Other windows | Repeated with 26 weeks after, and with 156 weeks before |

**A product counts as affected by the form only if all of these hold:**

1. The jump is significant after the Holm correction.
2. It is larger than at least 95% of the jumps found at fake dates for the same product.
3. It has the same direction in the other windows.
4. No other known event fits the timing. Student loans fail this in advance: federal loan payments restarted in
   October 2023 ([Pew](https://www.pew.org/en/research-and-analysis/articles/2023/11/06/as-federal-student-loan-payments-resume-heres-what-borrowers-need-to-know)).

The CFPB gives August 24, 2023 as the start. The study uses August 25, because all except 5 complaints on the 24th still
used the old product names.

## Reproducing it

```bash
cd dbt && uv run dbt build --profiles-dir . && cd ..
uv run complaint-radar form-change
```
