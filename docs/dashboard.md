# Dashboard guide

The [Tableau dashboard](https://public.tableau.com/views/ComplaintRadar_17972048001850/Theradar) follows one bank at a
time through three linked pages. The [website](https://complaint-radar-site.onrender.com) opens with the same radar, and
a bank chosen in either one stays chosen in the other. Figures cover November 2025 to October 2026.

## The three pages

Each page has one main chart. Clicking a mark in it changes everything beside it.

| Page | Its point | Click | What follows |
|---|---|---|---|
| The radar | JPMorgan Chase is 2nd by count and 20th for its size. Bread Financial is 8th and 1st | A bank, or a button that weighs banks by deposits or by card lending | Every bank's place, and the chosen bank's rate, fixes and months |
| Who fixes it | Synchrony, Barclays US, PNC, USAA and M&T Bank rise faster than the middle bank and fix less | A bank or a problem | What its customers report, and how often every bank fixes that problem |
| What and where | Georgia files 392 complaints per 100,000 people, six times the rate in Vermont | A state, a problem, or a button that shows the yearly change | The state's problems against the whole country, and the colors of the map |

On the website the same three pages are labeled Who stands out, Who puts it right and US map.

## How the pieces connect

- **The yardstick matters.** By deposits, Synchrony is 2nd and Goldman Sachs 15th. Weigh credit card complaints by the card
  loans each bank holds, and Synchrony is 7th of 19 and Goldman Sachs 3rd.
- **More complaints does not mean fewer fixes.** Across the 23 ranked banks, the two are almost unrelated (rank
  correlation -0.12). Bread Financial is highest for its size, yet fixes 39%, well above the middle bank's 21%.
- **The kind of problem matters more.** These companies fixed 28% of credit card complaints, 7% of mortgage complaints
  and under 1% of student loan complaints.
- **The same problem is handled very differently.** Barclays US fixed 7% of its credit card complaints.

## Where the charts can mislead

| Chart | Calculation | Keep in mind |
|---|---|---|
| Radar | Distance from the center is the place by complaints per $1 billion in deposits | Direction has no meaning. Card lenders hold few deposits for their number of customers, so they sit near the center |
| Radar, by card lending | Credit card complaints in 12 months per $1 billion in card loans the bank holds (FDIC, latest quarter) | Banks with fewer than 100 card complaints are left out, so 19 are placed. Two banks are turned a little so names do not overlap |
| Who fixes it | Change in that rate in a year, against the share of closed complaints that ended with money or another fix | The lines are the middle bank, so some banks are always on the wrong side of each. A name is left out where dots crowd |
| Its problems | Complaints in 12 months, and the share fixed | Problems with fewer than 20 complaints are left out |
| Its months | Complaints each month, without credit reporting | [Unusual jumps](jumps.md) can follow news coverage or a shared letter |
| The map | Complaints about every company / population x 100,000 | A high rate can mean more problems, or more people who know where to complain. Each problem has its own color scale, so shades cannot be compared between problems. Yearly changes are drawn as if they stop at -50% and +100%; point at a state for the real figure |
| Its problems, by state | The same rate for one state, against the whole country's | Coral is any rate above the country's, even a small difference |

A complaint is one customer's account, not proof of wrongdoing. The CFPB records whether a reply was on time, not how
many days it took. The dashboard is a snapshot until it is published again.

## Why so few charts

An earlier version had 19 charts on five pages, and they did not react to each other.
[Tableau's guidance](https://help.tableau.com/current/pro/desktop/en-us/dashboards_best_practices.htm) is two or three
views on a dashboard, so each page here has one main chart on a dark stage and at most three smaller pieces beside it.

## The map

State outlines are the Census Bureau's 2025 cartographic boundary file, in an equal-area projection, so a state's size on
the map is its real size. Alaska is the exception, at about a third of its width. Names are drawn where they fit; every
state, however small, is in the list beside the map.

## Rebuilding it

Copy the five `mart_*` result tables from the bucket's `processed/` folder into `data/tableau/`, and the
`state_outlines` file listed in `sources.yaml` into `data/raw/census/`. Then run:

```bash
uv run complaint-radar card-balances
uv run dashboards/build_dashboard.py
```

This writes `data/tableau/Complaint Radar.twbx`, and the headlines and state figures the website shows
(`website/src/dashboard.json`). The direction of each company on the radar is in `website/src/bearings.json`, which the
website and the dashboard share.

To publish, open the file in Tableau, choose **Server**, **Tableau Public**, **Save to Tableau Public As**, and keep
the name `Complaint Radar` so it replaces the current one at the same address. If the charts look blank, close the file
and open it again: exporting images from Tableau can leave the open window empty. Then replace the pictures in
`website/src/posters/`.
