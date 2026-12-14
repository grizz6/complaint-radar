# Dashboard guide

The [Tableau dashboard](https://public.tableau.com/app/profile/grishma.gajurel2394/viz/ComplaintRadar_17972048001850/Companyranking)
has four pages. This guide explains what each chart answers, how its number is
calculated, what it shows today and where it can mislead. Figures cover November 2025 to October 2026,
compared with the 12 months before.

## The idea in one minute

Capital One received the most complaints of any ranked company (38,934), yet it ranks fifth once deposits are
taken into account. JPMorgan Chase received 27,599 and ranks 20th of 23. Dividing by size changes the answer,
and that is why the project exists.

## Page 1: Company ranking

| Chart | Question | Calculation | What it shows |
|---|---|---|---|
| Three figures on top | What is high, and what is normal? | Highest rate, median rate, median change | Bread Financial has 741.4 complaints per $1 billion in deposits; the median company has 16.4 |
| Ranking bars | Who has the most complaints for their size? | Complaints / deposits in billions (or loans made in thousands) | Bread Financial, Synchrony and Barclays US lead |
| Size and complaints | Does size explain the count? | Each dot is a company; both axes are logarithmic | Dots rise to the right, so size explains much of the count. Dots high above their neighbors are the ones to look at |

**Where it can mislead:** the top three are card lenders. They hold few deposits for the number of customers they
serve, so the first measure makes them look worse. The Measure switch offers checking complaints per $1 billion
in deposits, where SoFi leads with 53.0, and mortgage complaints per 1,000 loans made, where Wells Fargo leads
with 29.7.

## Page 2: Better or worse

| Chart | Question | Calculation | What it shows |
|---|---|---|---|
| Change bars | Whose rate is rising? | Rate now / rate the year before, minus 1 | 21 of 23 companies rose; Huntington rose most, by 78% |
| Now against the year before | Is the rise large where the rate is already high? | The two rates, on logarithmic axes | Huntington's rate rose from 5.6 to 9.9, so its large percentage starts from a small base |
| Unusual months | Is one month responsible for the change? | Companies flagged for a single spike | Empty for the first measure. For checking, it flags Capital One, whose 44% fall follows a spike in January 2025 |

**Where it can mislead:** complaints to the CFPB are growing overall, so a rising rate is not by itself a sign that
one company got worse. The median rise was 23%; compare each company with that.

## Page 3: Company page

| Chart | Question | Calculation | What it shows (Synchrony) |
|---|---|---|---|
| Rank, rate and change | Where does this company stand on each measure? | Same figures as pages 1 and 2 | 2nd on all complaints, 19th on checking complaints |
| Complaints by month | When did it change? | Count by month since 2022 | A steady climb from 2024 |
| What complaints are about | Which product drives them? | Count by product, latest 12 months | Credit cards: 9,629 of 17,003 |
| Closed with money or another fix | How often does the customer get something? | Complaints closed with relief / complaints closed | 16%; the highest is Citibank with 45% |
| Answered on time | Does it respond by the deadline? | Share the CFPB marks as timely | 96.0%, the lowest of 29 companies |

**Where it can mislead:** the CFPB records whether an answer was on time, not how many days it took. The dashboard
cannot rank companies by speed, and 27 of 29 answered at least 99% on time.

## Page 4: State map

| Chart | Question | Calculation | What it shows |
|---|---|---|---|
| Map | Where do people complain most? | Complaints / population x 100,000, every company | The highest rates are concentrated in the South |
| All states | What is the exact order? | Same figure, as a list | Georgia 392, South Carolina 347, Mississippi 321 |

**Where it can mislead:** credit reporting is left out at first because it is most of the database and hides every
other product. The Product switch adds it back. The map shows the lower 48 states and DC; Alaska, Hawaii and
Puerto Rico are in the list.

## Limits that apply to every page

- A complaint is a customer's report, not proof of wrongdoing.
- Merged companies count as one for both years, so a merger does not look like a rise in complaints.
- Nelnet has no deposit rank and Ocwen has no mortgage rank, because the available size figure does not describe
  the business their complaints are about. Companies with fewer than 100 complaints are not ranked.
- The figures are a snapshot. The results in AWS refresh daily; the dashboard changes when its data files are
  rebuilt and it is published again.

## How it was checked

The numbers behind all 15 charts were read back from Tableau and compared with the published result tables, under
four combinations of the Measure, Company and Product switches. There were no differences.

## Rebuilding the data files

Copy the result tables (all except `mart_company_jumps`, which the dashboard does not use) from the bucket's `processed/` folder into `data/tableau/`, then run:

```bash
uv run dashboards/build_extract.py
```
