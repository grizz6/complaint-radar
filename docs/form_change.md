# Did the new complaint form change the numbers?

On August 25, 2023, the CFPB replaced the product list on its complaint form. This project maps the old names to the
new ones, but a mapping only fixes names. If the new form also led people to pick different products, long-term trends
would show a jump that has nothing to do with banks.

**Question:** after mapping, did any product's complaints jump when the form changed?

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
| Fake dates | The same model on every fourth week from April 2019 to August 2022, when the form did not change |
| Other windows | Repeated with 26 weeks after, and with 156 weeks before |

**A product counts as affected by the form only if all of these hold:**

1. The jump is significant after the Holm correction.
2. It is larger than at least 95% of the jumps found at fake dates for the same product.
3. It has the same direction in the other windows.
4. No other known event fits the timing. Student loans fail this in advance: federal loan payments restarted in
   October 2023.
