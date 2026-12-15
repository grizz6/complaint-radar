# Dashboard guide

The [Tableau dashboard](https://public.tableau.com/views/ComplaintRadar_17972048001850/Theradar) tells one story in
five linked pages. The [website](https://complaint-radar-site.onrender.com) opens with the same radar and shows every
dashboard page inside its Dashboard section. Figures cover November 2025 to October 2026, compared with the 12 months
before.

## The story

| Page | Its point | What backs it up |
|---|---|---|
| The radar | The biggest pile is not the biggest problem | JPMorgan Chase is 2nd by count and 20th for its size. Bread Financial is 8th by count and 1st for its size |
| Getting worse | 21 of 23 companies drew more complaints for their size | Huntington rose most, by 78%, from 5.6 to 9.9 per $1 billion in deposits. Only Capital One and SoFi fell |
| What goes wrong | Nearly all reply on time, far fewer make it right | 27 of 29 answered at least 99% on time. Citibank closed 45% with money or another fix; Ocwen, Rocket Mortgage, Freedom Mortgage and Nelnet closed under 1% |
| Where | The South speaks up most | Georgia has 392 complaints per 100,000 people, then South Carolina (347) and Mississippi (321) |
| One company | Look up yours | Places, months, products and fixes for any of the 29 companies |

## How to read the charts

| Chart | Calculation | Where it can mislead |
|---|---|---|
| Radar | Distance from the center is the company's place. The area of a dot is its number of complaints | Direction has no meaning; it only keeps names apart. Places are evenly spaced, so the gap between 1st and 2nd looks like any other |
| The same companies, two lists | Place by count on the left, by complaints per $1 billion in deposits on the right. Colored if it moves five places or more | Card lenders hold few deposits for their number of customers, which pushes them up the right-hand list |
| A year ago and now | Complaints per $1 billion in deposits, on a logarithmic scale | Complaints to the CFPB are growing overall, so compare a company with the others |
| Month by month | A month's complaints divided by that company's average since 2022, without credit reporting | Dark squares compare a company with itself, not with other companies |
| Unusual jump | At least 1.5 times the expected number, and at least 50 more (see [jumps](jumps.md)) | News coverage or a shared letter can cause one |
| What complaints are about | Share of the company's complaints in 12 months | A share, not a count: 50% of a small number is still small |
| Closed with money or another fix | Complaints closed with relief / complaints closed | The CFPB records whether a reply was on time, not how many days it took |
| State tiles | Complaints about every company / population x 100,000 | A high rate can mean more problems, or more people who know where to complain |

Limits that apply everywhere: a complaint is one customer's account, not proof of wrongdoing. Merged companies count
as one for both years. Companies with fewer than 100 complaints are not ranked, and Nelnet and Ocwen are left out
where the size figure does not describe their business. The dashboard is a snapshot; the website updates daily.

## Rebuilding it

Copy the five `mart_*` result tables from the bucket's `processed/` folder into `data/tableau/`, then run:

```bash
uv run dashboards/build_dashboard.py
```

This writes `data/tableau/Complaint Radar.twbx` with all five pages, and the headlines the website shows
(`website/src/dashboard.json`). Numbers in the headings come from the same tables as the charts. The direction of each
company on the radar is in `website/src/bearings.json`, which the website and the dashboard share.

To publish, open the file in Tableau, choose **Server**, **Tableau Public**, **Save to Tableau Public As**, and keep
the name `Complaint Radar` so it replaces the current one at the same address. Then replace the pictures in
`website/src/posters/` with images of the new pages.
