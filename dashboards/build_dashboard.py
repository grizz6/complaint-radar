# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=1.4", "pyshp>=3", "tableauhyperapi>=0.0.27579"]
# ///
# ruff: noqa: E501 (the workbook is XML, and breaking its lines makes it harder to read)
"""Build the three-page Tableau dashboard: its data files and the workbook itself.

Reads data/tableau/mart_*.parquet (copied from the S3 bucket) and the Census Bureau's state
outlines (state_outlines in sources.yaml), and writes
data/tableau/Complaint Radar.twbx, plus the headlines the website shows beside
each page (website/src/dashboard.json). Run with: uv run dashboards/build_dashboard.py
"""

from __future__ import annotations

import json
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import duckdb
from tableauhyperapi import Connection, CreateMode, HyperProcess, Telemetry, escape_string_literal
from us_map import outlines

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "tableau"
BEARINGS = ROOT / "website" / "src" / "bearings.json"  # shared with the website's radar
OUTLINES = ROOT / "data" / "raw" / "census" / "cb_2025_us_state_20m.zip"
OUTPUT = DATA / "Complaint Radar.twbx"
FOR_WEBSITE = ROOT / "website" / "src" / "dashboard.json"

# Each color has one job, here and on the website: coral is a problem, teal is ordinary data, gold
# is the current choice, and slate is context. The main chart of every page is drawn on a dark
# stage, so each has a lighter twin there. Checked for color blindness and contrast.
INK, MUTED, PAPER, SHEET = "#17332f", "#566a65", "#eef1ec", "#fdfdfb"
TEAL, CORAL, GOLD, PALE = "#0b8c7f", "#cf4a35", "#d99a12", "#adc5bc"
STAGE, RING, SOFT = "#0f2f2b", "#2f5a53", "#b5c9c2"  # the stage, its lines and its quiet words
STAGE_TEAL, STAGE_CORAL, STAGE_GOLD, STAGE_SLATE = "#35ad9b", "#ef6a50", "#ffd36b", "#7d978f"
RAMP = ["#1b4640", "#2f6a5c", "#7f9470", "#dc9a68", "#ff7a5c"]  # the map glows where it is worst

ALL = "all_per_billion_deposits"
MERGED = " (with Mr. Cooper)"
NO_CREDIT = "All except credit reporting"
WIDTH = 1200
EVERYTHING = "All combined"  # the same total, short enough for a chart
BALANCES = ROOT / "data" / "processed" / "fdic" / "card_balances.parquet"
MEMBERS = ROOT / "data" / "processed" / "company_members" / "company_members.parquet"
# The choices people can switch between.
BY_DEPOSITS, BY_CARDS = "By bank deposits", "By card lending"
NOW, YEARLY = "Complaints now", "Yearly change"
# Weighed by cards, these two land on a neighbor's name, so they turn a little (in degrees).
TURNED = {"Fifth Third": 38, "BMO US": 32}


# ---------------------------------------------------------------- data


def mart(name: str) -> str:
    source = f"read_parquet('{DATA / f'mart_{name}.parquet'}')"
    if not name.startswith("company"):
        return source
    # The full name does not fit beside a chart. The notes say who is included.
    return f"(SELECT * REPLACE (replace(company, '{MERGED}', '') AS company) FROM {source})"


# Product names short enough to sit beside a chart.
SHORT = """CASE product_category
    WHEN 'Money transfer or virtual currency' THEN 'Money transfer, crypto'
    WHEN 'Checking or savings account' THEN 'Checking, savings'
    WHEN 'Vehicle loan or lease' THEN 'Vehicle loan'
    WHEN 'Payday, title or personal loan' THEN 'Payday, personal loan'
    WHEN 'Debt or credit management' THEN 'Debt management'
    ELSE product_category END"""


def prepare(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Create the tables behind the charts and return the figures quoted in the text."""
    places = [(c.replace(MERGED, ""), d) for c, d in json.loads(BEARINGS.read_text()).items()]
    con.execute("CREATE TABLE bearings (company VARCHAR, degrees DOUBLE)")
    con.executemany("INSERT INTO bearings VALUES (?, ?)", places)
    con.execute(f"""
        CREATE TABLE ranked AS
        SELECT r.company, r.complaints, r.complaint_rate AS rate, r.rate_change_pct / 100 AS change,
               a.relief_pct / 100 AS fixed, r.rank_highest_rate AS size_rank,
               row_number() OVER (ORDER BY r.complaints DESC, r.company) AS count_rank,
               count(*) OVER () AS companies, r.period_start, r.period_end
        FROM {mart("company_rankings")} AS r JOIN {mart("company_responses")} AS a USING (company)
        WHERE r.measure = '{ALL}' AND r.rank_highest_rate IS NOT NULL
    """)
    missing = con.execute(
        "SELECT company FROM ranked ANTI JOIN bearings USING (company)"
    ).fetchall()
    if missing:
        raise SystemExit(f"Add these companies to {BEARINGS.name}: {missing}")
    con.execute(
        "CREATE TABLE middle AS SELECT median(change) AS change, median(fixed) AS fixed FROM ranked"
    )

    weigh_by_cards(con)
    con.execute("CREATE TABLE turned (company VARCHAR, extra DOUBLE)")
    con.executemany("INSERT INTO turned VALUES (?, ?)", list(TURNED.items()))
    # Distance from the center grows with the square root of the rank, so dots spread evenly.
    # Rings share the table with the dots; 99 keeps each out of the other's axis.
    con.execute(f"""
        CREATE TABLE "Radar" AS
        WITH both_ways AS (
            SELECT '{BY_DEPOSITS}' AS yardstick, company, complaints, rate, size_rank, count_rank,
                   companies, degrees FROM ranked JOIN bearings USING (company)
            UNION ALL SELECT '{BY_CARDS}', company, complaints, rate, size_rank, count_rank,
                             companies, degrees + coalesce(extra, 0)
                      FROM cards JOIN bearings USING (company) LEFT JOIN turned USING (company)
                      WHERE size_rank IS NOT NULL
        )
        SELECT company AS "Company", yardstick AS "Yardstick", 0 AS "Path",
               sqrt((size_rank - 0.5) / companies) * cos(radians(degrees)) AS "X",
               sqrt((size_rank - 0.5) / companies) * sin(radians(degrees)) AS "Y",
               99.0 AS "Line Y", complaints AS "Complaints", rate AS "Rate",
               count_rank AS "Place by count", size_rank AS "Place for size",
               CASE WHEN size_rank <= 5 THEN 'Top 5' WHEN size_rank <= 10 THEN '6 to 10'
                    ELSE 'Others' END AS "Band"
        FROM both_ways
        UNION ALL
        SELECT 'Ring ' || ring, yardstick, step,
               sqrt(least(1, ring / companies)) * cos(radians(step * 3)), 99.0,
               sqrt(least(1, ring / companies)) * sin(radians(step * 3)), 1, NULL, NULL, NULL, 'Line'
        FROM (SELECT DISTINCT yardstick, companies FROM both_ways),
             (VALUES (5), (10), (15), (99)) AS r(ring), range(0, 121) AS s(step)
    """)
    con.execute("""
        CREATE TABLE "Field" AS
        SELECT company AS "Company", 0 AS "Path", r.change AS "X", r.fixed AS "Y", 99.0 AS "Line Y",
               complaints AS "Complaints",
               CASE WHEN r.change > m.change AND r.fixed < m.fixed THEN 'Worse on both'
                    ELSE 'Others' END AS "Band"
        FROM ranked AS r, middle AS m
        UNION ALL SELECT 'Middle change', step, change, 99.0, step, 1, 'Line'
                  FROM middle, (VALUES (0.0), (0.5)) AS s(step)
        UNION ALL SELECT 'Middle fixes', (step + 1)::INT, step, 99.0, fixed, 1, 'Line'
                  FROM middle, (VALUES (-0.2), (0.9)) AS s(step)
    """)
    con.execute(f"""
        CREATE TABLE "Chosen" AS
        SELECT a.company AS "Company", '{BY_DEPOSITS}' AS "Yardstick",
               CASE WHEN r.company IS NULL THEN 'Not ranked for its size'
                    ELSE format('#{{}} of {{}} for its size, #{{}} by count', size_rank, companies, count_rank)
               END AS "Place",
               CASE WHEN r.company IS NULL THEN 'Its deposits do not fit its complaints'
                    ELSE format('{{:.1f}} per $1 billion in deposits', rate) END AS "Rate",
               CASE WHEN r.company IS NULL THEN 'So it has no rate to compare'
                    ELSE 'The rate is ' || {spoken("r.change")} END AS "Trend",
               format('{{:.0f}}% ended with a fix (middle: {{:.0f}}%)',
                      round(a.relief_pct), round(m.fixed * 100)) AS "Fixes"
        FROM {mart("company_responses")} AS a LEFT JOIN ranked AS r USING (company), middle AS m
        UNION ALL
        SELECT a.company, '{BY_CARDS}',
               CASE WHEN size_rank IS NULL THEN 'Not ranked by card lending'
                    ELSE format('#{{}} of {{}} for its cards, #{{}} by count', size_rank, companies, count_rank) END,
               CASE WHEN size_rank IS NULL THEN 'Few card complaints or card loans'
                    ELSE format('{{:.1f}} per $1 billion in card loans', rate) END,
               CASE WHEN size_rank IS NULL THEN 'So it has no rate to compare'
                    ELSE 'The rate is ' || {spoken("c.change")} END,
               CASE WHEN size_rank IS NULL THEN ' '
                    ELSE format('{{:.0f}}% ended with a fix (middle: {{:.0f}}%)', round(c.fixed * 100),
                                round((SELECT median(fixed) FROM cards WHERE size_rank IS NOT NULL) * 100)) END
        FROM {mart("company_responses")} AS a LEFT JOIN cards AS c USING (company)
    """)
    con.execute(f"""
        CREATE TABLE "Months" AS
        SELECT company AS "Company", month_received AS "Month", complaints AS "Complaints",
               expected_complaints AS "Expected",
               CASE WHEN is_jump THEN 'Unusual jump' ELSE 'Usual' END AS "Kind"
        FROM {mart("company_jumps")}
        WHERE month_received BETWEEN DATE '2022-01-01' AND (SELECT any_value(period_end) FROM ranked)
    """)
    con.execute(f"""
        CREATE TABLE "Problems" AS
        WITH latest AS (
            SELECT company, {SHORT} AS product, sum(complaints) AS n,
                   sum(closed_with_relief) / nullif(sum(closed_complaints), 0) AS fixed
            FROM {mart("company_monthly")}, (SELECT DISTINCT period_start, period_end FROM ranked)
            WHERE month_received BETWEEN period_start AND period_end
            GROUP BY ALL
        )
        SELECT company AS "Company", product AS "Product", n::BIGINT AS "Complaints", fixed AS "Fixed",
               format('{{:,}}, {{:.0f}}% fixed', n::BIGINT, round(fixed * 100)) AS "Label",
               CASE WHEN fixed < 0.1 THEN 'Rarely fixed' ELSE 'Others' END AS "Band",
               row_number() OVER (PARTITION BY company ORDER BY n DESC) AS "Place"
        FROM latest WHERE n >= 20
    """)
    # Every bank on one problem. Three rows keep dots with the same share apart.
    con.execute("""
        CREATE TABLE "Fixers" AS
        SELECT "Company", "Product", "Fixed", "Complaints",
               (row_number() OVER (PARTITION BY "Product" ORDER BY "Fixed", "Company") % 3 - 1)::DOUBLE
                   AS "Row"
        FROM "Problems" WHERE "Complaints" >= 50 AND "Fixed" IS NOT NULL
    """)
    con.execute("""CREATE TABLE "Switch" ("Option" VARCHAR, "One" BIGINT)""")
    con.executemany(
        'INSERT INTO "Switch" VALUES (?, 1)', [(BY_DEPOSITS,), (BY_CARDS,), (NOW,), (YEARLY,)]
    )
    con.execute(f"""
        CREATE TABLE "States" AS
        WITH source AS (
            SELECT state_name, state_code, population, {SHORT} AS product, complaints AS n,
                   prior_complaints AS prior
            FROM {mart("state_rates")} WHERE product_category <> 'Credit reporting'
        ), choices AS (
            SELECT * FROM source
            UNION ALL SELECT state_name, state_code, any_value(population), '{EVERYTHING}', sum(n),
                             sum(prior)
                      FROM source GROUP BY ALL
        ), nation AS (
            SELECT product, sum(n) / sum(population) * 100000 AS rate FROM choices GROUP BY ALL
        ), placed AS (
            SELECT *, n / population * 100000 AS rate, n / nullif(prior, 0) - 1 AS change,
                   row_number() OVER (PARTITION BY product ORDER BY n / population DESC) AS place,
                   count(*) OVER (PARTITION BY product) AS places
            FROM choices
        )
        SELECT state_name AS "State", state_code AS "Code", product AS "Product",
               n::BIGINT AS "Complaints", p.rate AS "Per 100,000", nation.rate AS "Nation",
               change AS "Change", place AS "Place",
               format('{{:,.0f}} vs {{:,.0f}}', round(p.rate), round(nation.rate)) AS "Label",
               format('{{:,.0f}} per 100,000 people', round(p.rate)) AS "Rate",
               CASE WHEN product = '{EVERYTHING}' THEN 'All problems combined' ELSE product END
                   AS "About",
               format('#{{}} of {{}}, {{}}', place, places, {spoken("change")}) AS "Standing",
               CASE WHEN p.rate > nation.rate THEN 'Above the country' ELSE 'Below' END AS "Band"
        FROM placed AS p JOIN nation USING (product)
    """)
    draw_states(con)
    con.execute(f"""
        CREATE TABLE "Nation" AS
        WITH fixes AS (
            SELECT product_category, sum(closed_with_relief) / sum(closed_complaints) AS fixed
            FROM {mart("company_monthly")}, (SELECT DISTINCT period_start, period_end FROM ranked)
            WHERE month_received BETWEEN period_start AND period_end GROUP BY ALL
        ), source AS (
            SELECT product_category, complaints, prior_complaints FROM {mart("state_rates")}
            WHERE product_category <> 'Credit reporting'
        ), people AS (
            SELECT sum(population) AS n
            FROM (SELECT DISTINCT state_name, population FROM {mart("state_rates")})
        ), listed AS (
            SELECT product_category AS product, sum(complaints) AS n, sum(prior_complaints) AS prior
            FROM source GROUP BY ALL
            UNION ALL SELECT '{NO_CREDIT}', sum(complaints), sum(prior_complaints) FROM source
        )
        SELECT product AS "Product", listed.n::BIGINT AS "Complaints",
               listed.n / people.n * 100000 AS "Per 100,000", listed.n / prior - 1 AS "Change",
               fixed AS "Fixed"
        FROM listed LEFT JOIN fixes ON product = product_category, people
    """)
    return figures(con)


def weigh_by_cards(con: duckdb.DuckDBPyConnection) -> None:
    """Card complaints against the card loans each bank holds: a fairer size for card lenders."""
    if not BALANCES.exists():
        raise SystemExit("Run first: uv run complaint-radar card-balances")
    con.execute(f"""
        CREATE TABLE cards AS
        WITH owed AS (
            SELECT replace(m.company, '{MERGED}', '') AS company, b.quarter,
                   sum(b.card_balances) / 1e9 AS billions
            FROM read_parquet('{BALANCES}') AS b
            JOIN read_parquet('{MEMBERS}') AS m
              ON m.member_type = 'fdic_cert' AND m.member_id = b.cert::VARCHAR
            GROUP BY ALL
        ), wrote AS (
            SELECT company, sum(complaints) FILTER (month_received BETWEEN period_start AND period_end) AS n,
                   sum(complaints) FILTER (month_received BETWEEN period_start - INTERVAL 1 YEAR
                                           AND period_start - INTERVAL 1 DAY) AS prior,
                   sum(closed_with_relief) FILTER (month_received BETWEEN period_start AND period_end)
                     / nullif(sum(closed_complaints) FILTER (month_received BETWEEN period_start AND period_end), 0)
                     AS fixed
            FROM {mart("company_monthly")}, (SELECT DISTINCT period_start, period_end FROM ranked)
            WHERE product_category = 'Credit card' GROUP BY ALL
        ), rated AS (
            SELECT company, n::BIGINT AS complaints, n / new.billions AS rate, fixed,
                   (n / new.billions) / (prior / old.billions) - 1 AS change,
                   n >= 100 AS enough
            FROM wrote JOIN (SELECT * FROM owed WHERE quarter = (SELECT max(quarter) FROM owed)) AS new
                         USING (company)
                  LEFT JOIN (SELECT * FROM owed WHERE quarter = (SELECT min(quarter) FROM owed)) AS old
                         USING (company)
        )
        SELECT * EXCLUDE (enough),
               CASE WHEN enough THEN row_number() OVER (PARTITION BY enough ORDER BY rate DESC) END AS size_rank,
               CASE WHEN enough THEN row_number() OVER (PARTITION BY enough ORDER BY complaints DESC) END AS count_rank,
               count(*) FILTER (enough) OVER () AS companies
        FROM rated
    """)


def spoken(change: str) -> str:
    """SQL that says a change the way a person would."""
    return f"""CASE WHEN {change} IS NULL THEN 'new this year'
        WHEN abs({change}) < 0.005 THEN 'no change in a year'
        ELSE format('{{}} {{:.0f}}% in a year', CASE WHEN {change} > 0 THEN 'up' ELSE 'down' END,
                    round(round(abs({change}) * 100, 6))) END"""  # 28.5 becomes 29, as on the website


# A name is drawn inside its state only where this much room (in kilometers) surrounds it.
ROOM = 72
SHADES = 40


def draw_states(con: duckdb.DuckDBPyConnection) -> None:
    """The map: every point of every border, once per problem, so a click can recolor it."""
    if not OUTLINES.exists():
        raise SystemExit(f"Download the state_outlines file in sources.yaml to {OUTLINES}")
    points, names = [], []
    for state in outlines(OUTLINES):
        names.append((state.code, *state.label, state.room))
        for piece, ring in enumerate(state.pieces):
            points += [(state.code, piece, step, x, y) for step, (x, y) in enumerate(ring)]
    con.execute(
        "CREATE TABLE points (abbr VARCHAR, piece INTEGER, step INTEGER, x DOUBLE, y DOUBLE)"
    )
    con.begin()  # one transaction, or 14,000 small writes
    con.executemany("INSERT INTO points VALUES (?, ?, ?, ?, ?)", points)
    con.commit()
    con.execute("CREATE TABLE names (abbr VARCHAR, x DOUBLE, y DOUBLE, room DOUBLE)")
    con.executemany("INSERT INTO names VALUES (?, ?, ?, ?)", names)
    missing = con.execute(
        """SELECT DISTINCT "Code" FROM "States" ANTI JOIN names ON abbr = "Code" """
    ).fetchall()
    if missing:
        raise SystemExit(f"No outline for {missing}")
    # Tableau cannot write on a filled shape, so a state's name is the label of a line with a
    # single point. That shows as a small dot, so it gets the color of the state under it.
    # Yearly changes stop at -50% and +100%, or one small state would dim all the others.
    con.execute(f"""
        CREATE TABLE "Map" AS
        WITH views AS (
            SELECT *, '{NOW}' AS view, "Per 100,000" AS value FROM "States"
            UNION ALL SELECT *, '{YEARLY}', least(1, greatest(-0.5, coalesce("Change", 0))) FROM "States"
        ), shade AS (
            SELECT *, (value - min(value) OVER one) / (max(value) OVER one - min(value) OVER one) AS depth
            FROM views WINDOW one AS (PARTITION BY "Product", view)
        )
        SELECT "State", "Product", view AS "View", value AS "Value", piece AS "Piece", step AS "Path",
               x AS "X", y AS "Y", y AS "Line Y", "Complaints", "Per 100,000", "Change", "Place",
               '' AS "Dark name", '' AS "Light name", '' AS "Shade"
        FROM shade JOIN points ON abbr = "Code"
        UNION ALL
        SELECT "State", "Product", view, value, -1, 0, x, {NOWHERE}, y, "Complaints", "Per 100,000",
               "Change", "Place", CASE WHEN depth >= 0.45 THEN "Code" ELSE '' END,
               CASE WHEN depth >= 0.45 THEN '' ELSE "Code" END,
               'Shade ' || least({SHADES} - 1, floor(depth * {SHADES}))::INT
        FROM shade JOIN names ON abbr = "Code" WHERE room >= {ROOM}
    """)


NOWHERE = 99_999.0  # off the map


def figures(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Numbers used in headings come from the same tables as the charts."""

    def one(sql: str) -> tuple:
        return con.execute(sql).fetchone()

    start, end, companies = one(
        "SELECT any_value(period_start), any_value(period_end), count(*) FROM ranked"
    )
    drop = one(
        "SELECT company, count_rank, size_rank FROM ranked ORDER BY size_rank - count_rank DESC"
    )
    top = one("SELECT company, count_rank FROM ranked WHERE size_rank = 1")
    worry = [
        r[0]
        for r in con.execute(
            """SELECT "Company" FROM "Field" WHERE "Band" = 'Worse on both'
               ORDER BY "Complaints" DESC"""
        ).fetchall()
    ]
    fixes = dict(con.execute('SELECT "Product", "Fixed" FROM "Nation"').fetchall())
    states = con.execute(
        f"""SELECT "State", "Per 100,000" FROM "States" WHERE "Product" = '{EVERYTHING}'
            ORDER BY "Place" LIMIT 3"""
    ).fetchall()
    lowest = one(
        f"""SELECT "State", "Per 100,000" FROM "States"
            WHERE "Product" = '{EVERYTHING}' AND "State" <> 'Puerto Rico' ORDER BY "Place" DESC"""
    )
    return {
        "state_low": lowest[0],
        "state_low_rate": f"{lowest[1]:,.0f}",
        "ratio": f"{states[0][1] / lowest[1]:.0f}",
        "period": f"{start:%B %Y} to {end:%B %Y}",
        "companies": str(companies),
        "drop": drop[0],
        "drop_count": ordinal(drop[1]),
        "drop_size": ordinal(drop[2]),
        "top": top[0],
        "top_count": ordinal(top[1]),
        "worry_count": NUMBERS[len(worry)],
        "worry": ", ".join(worry[:-1]) + " and " + worry[-1],
        "worst": worry[0],
        "card_fixed": f"{fixes['Credit card']:.0%}",
        "mortgage_fixed": f"{fixes['Mortgage']:.0%}",
        "state": states[0][0],
        "state_rate": f"{states[0][1]:,.0f}",
        "state_next": f"{states[1][0]} and {states[2][0]}",
    }


NUMBERS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]


def for_website(con: duckdb.DuckDBPyConnection) -> dict[str, list[dict]]:
    """State and national figures the website shows, which its daily files do not hold."""

    def rows(sql: str) -> list[dict]:
        result = con.execute(sql)
        names = [column[0] for column in result.description]
        return [dict(zip(names, row, strict=True)) for row in result.fetchall()]

    return {
        "states": rows(
            f"""SELECT "State" AS name, "Code" AS code, round("Per 100,000", 3) AS rate, "Complaints" AS complaints,
                       round("Change" * 100, 1) AS change
                FROM "States" WHERE "Product" = '{EVERYTHING}' ORDER BY "Place" """
        ),
        "cards": rows(
            """SELECT company, complaints, round(rate, 1) AS rate, round(change * 100, 1) AS change
               FROM cards WHERE size_rank IS NOT NULL ORDER BY size_rank"""
        ),
        # What usually happens to each kind of complaint, shown beside the classifier's answer.
        "outcomes": rows(
            f"""WITH shares AS (
                    SELECT product_category AS product, company,
                           sum(closed_complaints) AS closed, sum(closed_with_relief) AS fixed
                    FROM {mart("company_monthly")}, (SELECT DISTINCT period_start, period_end FROM ranked)
                    WHERE month_received BETWEEN period_start AND period_end GROUP BY ALL
                ), best AS (
                    SELECT product, company, round(100 * fixed / closed, 1) AS share,
                           row_number() OVER (PARTITION BY product ORDER BY fixed / closed DESC) AS place,
                           count(*) OVER (PARTITION BY product) AS companies
                    FROM shares WHERE closed >= 100
                )
                SELECT s.product, round(100 * sum(s.fixed) / sum(s.closed), 1) AS fixed,
                       sum(s.closed)::INT AS closed, any_value(b.company) AS best,
                       any_value(b.share) AS best_share, any_value(b.companies) AS companies
                FROM shares AS s LEFT JOIN best AS b ON b.product = s.product AND b.place = 1
                GROUP BY s.product ORDER BY closed DESC"""
        ),
        "products": rows(
            """SELECT "Product" AS name, round("Per 100,000", 3) AS rate,
                      "Complaints" AS complaints, round("Change" * 100, 1) AS change
               FROM "Nation" ORDER BY "Complaints" DESC"""
        ),
    }


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


# ---------------------------------------------------------------- workbook pieces

DOTS = {"Chosen": STAGE_GOLD, "Line": RING}


def shades() -> dict[str, str]:
    """The map's colors in small steps, worked out the way Tableau blends them."""
    parts = [[int(color[i : i + 2], 16) for i in (1, 3, 5)] for color in RAMP]
    found = {}
    for shade in range(SHADES):
        at = (shade + 0.5) / SHADES * (len(parts) - 1)
        low, share = parts[int(at)], at % 1
        mix = [a + (b - a) * share for a, b in zip(low, parts[int(at) + 1], strict=True)]
        found[f"Shade {shade}"] = "#" + "".join(f"{round(c):02x}" for c in mix)
    return found


COLORS = {
    "Radar": {"Look": {"Top 5": STAGE_CORAL, "6 to 10": STAGE_TEAL, "Others": STAGE_SLATE, **DOTS}},
    "Field": {"Look": {"Worse on both": STAGE_CORAL, "Others": STAGE_SLATE, **DOTS}},
    "Months": {"Kind": {"Unusual jump": CORAL, "Usual": PALE}},
    "Problems": {"Look": {"Chosen": GOLD, "Rarely fixed": CORAL, "Others": TEAL}},
    "Fixers": {"Look": {"Chosen": GOLD, "Others": PALE}},
    "States": {"Look": {"Chosen": GOLD, "Above the country": CORAL, "Below": TEAL}},
    "Map": {"Look": {"Chosen": STAGE_GOLD, "Others": STAGE, **shades()}},
    "Switch": {"Look": {"Chosen": STAGE_GOLD, "Others": RING}},
}
# Columns Tableau works out itself, because they depend on what the reader clicked.
ON = "[Option] = [Parameters].[Yardstick] OR [Option] = [Parameters].[View]"
CLICKED = {
    "Radar": {"Look": "IF [Company] = [Parameters].[Company] THEN 'Chosen' ELSE [Band] END"},
    "Field": {
        "Look": "IF [Company] = [Parameters].[Company] THEN 'Chosen' ELSE [Band] END",
        "Name": "IF [Company] = [Parameters].[Company] OR [Band] = 'Worse on both' "
        "THEN [Company] ELSE '' END",
    },
    "Problems": {"Look": "IF [Product] = [Parameters].[Problem] THEN 'Chosen' ELSE [Band] END"},
    "Fixers": {
        "Look": "IF [Company] = [Parameters].[Company] THEN 'Chosen' ELSE 'Others' END",
        "Name": "IF [Company] = [Parameters].[Company] THEN [Company] ELSE '' END",
    },
    "Switch": {
        "Look": f"IF {ON} THEN 'Chosen' ELSE 'Others' END",
        "On": f"IF {ON} THEN [Option] ELSE '' END",
        "Off": f"IF {ON} THEN '' ELSE [Option] END",
    },
    "States": {"Look": "IF [Product] = [Parameters].[Product] THEN 'Chosen' ELSE [Band] END"},
    "Map": {
        "Look": "IF [Shade] <> '' THEN [Shade] ELSEIF [State] = [Parameters].[State] "
        "THEN 'Chosen' ELSE 'Others' END"
    },
}
TABLES = (
    "Radar", "Field", "Chosen", "Months", "Problems", "Fixers", "States", "Map", "Switch",
)  # fmt: skip
FORMATS = {
    "Complaints": "n#,##0", "Expected": "n#,##0", "Rate": "n#,##0.0", "Per 100,000": "n#,##0", "Nation": "n#,##0",
    "Change": "p+0%;-0%", "Fixed": "p0%",
    # The two axes of "Who fixes it". The radar never shows its own as numbers.
    "X": "p+0%;-0%", "Y": "p0%",
}  # fmt: skip
SQL_TYPES = {"VARCHAR": ("string", "129"), "DOUBLE": ("real", "5"), "DATE": ("date", "7")}


def guid(name: str) -> str:
    """The same id on every build, so links between pages keep working."""
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"complaint-radar/{name}")).upper() + "}"


@dataclass
class Table:
    name: str
    columns: dict[str, str]  # column name -> Tableau type
    colors: dict[str, dict[str, str]] = field(default_factory=dict)  # column -> value -> color
    clicked: dict[str, str] = field(default_factory=dict)  # column -> formula

    @property
    def source(self) -> str:
        return "federated." + uuid.uuid5(uuid.NAMESPACE_URL, self.name).hex[:28]

    def dim(self, column: str) -> str:
        return f"[{self.source}].[none:{column}:nk]"

    def num(self, column: str) -> str:
        return f"[{self.source}].[sum:{column}:qk]"

    def one(self, column: str) -> str:
        """A category shown as text only, so it does not split the marks."""
        return f"[{self.source}].[attr:{column}:nk]"

    def step(self, column: str) -> str:
        return f"[{self.source}].[none:{column}:qk]"

    def part(self, column: str, part: str) -> str:
        return f"[{self.source}].[{part}:{column}:ok]"

    def column_xml(self, column: str) -> str:
        kind = self.columns[column]
        number = kind in ("integer", "real")
        shape = (
            'role="measure" type="quantitative"'
            if number
            else (f'role="dimension" type="{"ordinal" if kind == "date" else "nominal"}"')
        )
        fmt = f' default-format="{FORMATS[column]}"' if column in FORMATS and number else ""
        return f'<column datatype="{kind}"{fmt} name="[{column}]" {shape} />'

    def clicked_xml(self) -> str:
        return "".join(
            f'<column caption="{name}" datatype="string" name="[{name}]" role="dimension" '
            f'type="nominal"><calculation class="tableau" formula={quoteattr(formula)} /></column>'
            for name, formula in self.clicked.items()
        )

    def instance_xml(self, ref: str) -> str:
        inner = ref.split("].[")[1].rstrip("]")
        part, column, key = inner.split(":")
        derivation = {
            "none": "None", "sum": "Sum", "attr": "Attribute", "yr": "Year", "mn": "Month"
        }[part]  # fmt: skip
        kind = {"nk": "nominal", "qk": "quantitative", "ok": "ordinal"}[key]
        name = f"[{column}]"
        return (
            f'<column-instance column="{name}" derivation="{derivation}" name="[{inner}]" '
            f'pivot="key" type="{kind}" />'
        )


@dataclass
class Choice:
    """A parameter: one control that several charts listen to."""

    id: str
    caption: str
    value: str
    members: list[str] = field(default_factory=list)

    def xml(self, with_members: bool = True) -> str:
        members = "".join(
            f"<member value={quoteattr(chr(34) + m + chr(34))} />" for m in self.members
        )
        members = f"<members>{members}</members>" if with_members else ""
        value = quoteattr(f'"{self.value}"')
        return (
            f'<column caption="{self.caption}" datatype="string" name="[{self.id}]" '
            f'param-domain-type="list" role="measure" type="nominal" value={value}>'
            f'<calculation class="tableau" formula={value} />{members}</column>'
        )


def choices(
    bank: str = "", names=(), products=(), state: str = "", states=(), problems=()
) -> list[Choice]:
    return [
        Choice("Company", "Company", bank, list(names)),
        Choice("Product", "Product", EVERYTHING, [EVERYTHING, *products]),
        Choice("State", "State", state, list(states)),
        Choice("Problem", "Problem", "Credit card", list(problems)),
        Choice("Yardstick", "Yardstick", BY_DEPOSITS, [BY_DEPOSITS, BY_CARDS]),
        Choice("View", "View", NOW, [NOW, YEARLY]),
    ]


def listened_to(clicked: dict[str, str]) -> list[Choice]:
    """The choices a table's own formulas depend on."""
    return [c for c in choices() if any(f"[{c.id}]" in x for x in clicked.values())]


@dataclass
class Link:
    """A click in one chart that sets a choice, which the other charts then follow."""

    page: str
    sheet: str
    source: str
    choice: Choice

    def xml(self, index: int) -> str:
        return (
            f'<edit-parameter-action caption={quoteattr(f"Choose on {self.page}")} name="[Action{index}]">'
            '<activation type="on-select" />'
            f'<source dashboard={quoteattr(self.page)} type="sheet" worksheet={quoteattr(self.sheet)} />'
            "<params>"
            f'<param name="source-field" value={quoteattr(self.source)} />'
            f'<param name="target-parameter" value="[Parameters].[{self.choice.id}]" />'
            "</params></edit-parameter-action>"
        )


def run(
    text: str, size: float = 10, color: str = INK, font: str = "Tableau Book", bold=False
) -> str:
    weight = ' bold="true"' if bold else ""
    return (
        f'<run{weight} fontcolor="{color}" fontname="{font}" fontsize="{size}">{escape(text)}</run>'
    )


BREAK = "<run>Æ\n</run>"


def text(*runs: str) -> str:
    return f"<formatted-text>{''.join(runs)}</formatted-text>"


def tooltip(title: str, *lines: tuple[str, str]) -> str:
    parts = [run(f"<{title}>", 12, font="Tableau Semibold")]
    for label, ref in lines:
        parts += [BREAK, run(f"{label} ", 10, MUTED), run(f"<{ref}>", 10, font="Tableau Semibold")]
    return f'<customized-tooltip show-buttons="false">{text(*parts)}</customized-tooltip>'


def hint(words: str) -> str:
    """What a guide line says, instead of the numbers it is drawn from."""
    return f'<customized-tooltip show-buttons="false">{text(run(words, 10, MUTED))}</customized-tooltip>'


def palette(ref: str, colors: dict[str, str]) -> str:
    buckets = "".join(
        f'<map to="{c}"><bucket>{escape(chr(34) + k + chr(34))}</bucket></map>'
        for k, c in colors.items()
    )
    return f'<encoding attr="color" field="{ref}" type="palette">{buckets}</encoding>'


def ramp(ref: str, low=None, high=None, colors: list[str] = RAMP, center=None) -> str:
    steps = "".join(f"<color>{c}</color>" for c in colors)
    ends = f'max="{high}" min="{low}" ' if low is not None else ""
    middle = f'center="{center}" ' if center is not None else ""
    kind = "ordered-diverging" if center is not None else "ordered-sequential"
    return (
        f'<encoding attr="color" {middle}field="{ref}" {ends}type="custom-interpolated">'
        f'<color-palette custom="true" name="" type="{kind}">{steps}</color-palette></encoding>'
    )


def axis(
    ref: str, scope: str, low=None, high=None, log=False, dual=False, show=False, title=""
) -> str:
    out = f'<format attr="title" class="0" field="{ref}" scope="{scope}" value="{title}" />'
    if not show:
        out += f'<format attr="display" class="0" field="{ref}" scope="{scope}" value="false" />'
    if low is not None or log or dual:
        bounds = f'max="{high}" min="{low}" range-type="fixed" ' if low is not None else ""
        out = (
            f'<encoding attr="space" class="0" field="{ref}" field-type="quantitative" '
            f"{'fold=' + chr(34) + 'true' + chr(34) + ' ' if dual else ''}{bounds}"
            f'{"scale=" + chr(34) + "log" + chr(34) + " " if log else ""}scope="{scope}" type="space" />'
        ) + out
    return out


@dataclass
class Pane:
    mark: str
    color: str = ""
    label: str = ""
    more_labels: tuple[str, ...] = ()
    label_style: str = ""  # a customized-label, when the plain value is not enough
    size: str = ""
    detail: tuple[str, ...] = ()
    path: str = ""
    tips: tuple[str, ...] = ()
    tooltip: str = ""
    style: dict[str, str] = field(default_factory=dict)
    cell: dict[str, str] = field(default_factory=dict)
    label_font: dict[str, str] = field(default_factory=dict)
    axis_name: str = ""

    def refs(self) -> list[str]:
        return [r for r in (self.color, self.label, self.size, self.path, *self.detail, *self.tips,
                             *self.more_labels) if r]  # fmt: skip

    def xml(self, index: int) -> str:
        named = (
            f' id="{index}" y-axis-name="{self.axis_name}"'
            if self.axis_name.startswith("[")
            else ""
        )
        if self.axis_name.startswith("x"):
            named = f' id="{index}" x-axis-name="{self.axis_name[1:]}"'
        encodings = "".join(
            f'<{tag} column="{ref}" />'
            for tag, ref in (
                ("color", self.color),
                ("size", self.size),
                ("text", self.label),
                ("path", self.path),
                *(("text", m) for m in self.more_labels),
                *(("lod", d) for d in self.detail),
                *(("tooltip", t) for t in self.tips),
            )
            if ref
        )
        look = "".join(f'<format attr="{k}" value="{v}" />' for k, v in self.style.items())
        cell = "".join(f'<format attr="{k}" value="{v}" />' for k, v in self.cell.items())
        font = "".join(f'<format attr="{k}" value="{v}" />' for k, v in self.label_font.items())
        rules = f'<style-rule element="mark">{look}</style-rule>' if look else ""
        rules += f'<style-rule element="cell">{cell}</style-rule>' if cell else ""
        rules += f'<style-rule element="datalabel">{font}</style-rule>' if font else ""
        return (
            f'<pane{named} selection-relaxation-option="selection-relaxation-allow">'
            f'<view><breakdown value="auto" /></view><mark class="{self.mark}" />'
            f"<encodings>{encodings}</encodings>{self.tooltip}{self.label_style}"
            f"<style>{rules}</style></pane>"
        )


@dataclass
class Sheet:
    name: str
    table: Table
    rows: str
    cols: str
    panes: list[Pane]
    title: str = ""
    marks: str = ""  # color rules
    axes: str = ""
    choice: tuple[tuple[str, Choice], ...] = ()  # columns that must equal a parameter
    keep: tuple[str, list[str]] | None = None  # column and the values to keep
    at_most: tuple[str, int] | None = None
    sorts: list[tuple[str, str, str]] = field(default_factory=list)
    name_width: int = 0  # pixels kept for the names on the left
    background: str = SHEET
    listens: bool = False  # uses a column that depends on a choice
    extra_style: str = ""
    header_font: int = 10

    def xml(self) -> str:
        t = self.table
        calcs, filters, slices = "", "", ""
        refs = [r for p in self.panes for r in p.refs()] + [s for x in self.sorts for s in x[:2]]
        for shelf in (self.rows, self.cols):
            refs += ["[" + r for r in shelf.replace("(", "").replace(")", "").replace(" + ", " / ")
                     .replace("[" + t.source, "\0[" + t.source).replace(" / ", "")
                     .split("\0[") if r]  # fmt: skip
        for column, parameter in self.choice:
            chosen = f"chosen_{column.lower()}"
            calcs += (
                f'<column caption="Chosen {column.lower()}" datatype="boolean" name="[{chosen}]" '
                f'role="dimension" type="nominal"><calculation class="tableau" '
                f'formula="[{column}] = [Parameters].[{parameter.id}]" /></column>'
            )
            ref = f"[{t.source}].[none:{chosen}:nk]"
            refs.append(ref)
            filters += (
                f'<filter class="categorical" column="{ref}"><groupfilter function="member" '
                f'level="[none:{chosen}:nk]" member="true" /></filter>'
            )
            slices += f"<column>{ref}</column>"
        if self.keep:
            column, values = self.keep
            ref = t.dim(column)
            refs.append(ref)
            members = "".join(
                f'<groupfilter function="member" level="[none:{column}:nk]" '
                f"member={quoteattr(chr(34) + v + chr(34))} />"
                for v in values
            )
            filters += (
                f'<filter class="categorical" column="{ref}"><groupfilter function="union">{members}'
                "</groupfilter></filter>"
            )
            slices += f"<column>{ref}</column>"
        if self.at_most:
            column, top = self.at_most
            shown = "shown_" + column.lower().replace(" ", "_")  # two sheets may count differently
            calcs += (
                '<column caption="Shown" datatype="boolean" name="['
                + shown
                + ']" role="dimension" '
                f'type="nominal"><calculation class="tableau" formula="[{column}] &lt;= {top}" />'
                "</column>"
            )
            ref = f"[{t.source}].[none:{shown}:nk]"
            refs.append(ref)
            filters += (
                f'<filter class="categorical" column="{ref}"><groupfilter function="member" '
                f'level="[none:{shown}:nk]" member="true" /></filter>'
            )
            slices += f"<column>{ref}</column>"
        unique = sorted(set(refs))
        first = self.rows.strip("()").split(" / ")[0]
        widths = (
            f'<format attr="width" field="{first}" value="{self.name_width}" />'
            if self.name_width
            else ""
        )
        parameters = depends = ""
        if self.choice or self.listens:
            parameters = '<datasource name="Parameters" />'
            used = {c.id: c for c in [c for _, c in self.choice] + listened_to(t.clicked)}.values()
            depends = (
                '<datasource-dependencies datasource="Parameters">'
                f"{''.join(c.xml(with_members=False) for c in used)}</datasource-dependencies>"
            )
        sorts = "".join(
            f'<computed-sort column="{c}" direction="{d}" using="{by}" />'
            for c, by, d in self.sorts
        )
        title = (
            f"<layout-options><title>{text(run(self.title, 12, font='Tableau Semibold'))}</title>"
            "</layout-options>"
            if self.title
            else ""
        )
        off = "".join(
            f'<style-rule element="{e}"><format attr="stroke-size" scope="{s}" value="0" />'
            f'<format attr="line-visibility" scope="{s}" value="off" /></style-rule>'
            for e in ("gridline", "zeroline", "table-div", "header-div", "dropline")
            for s in ("rows", "cols")
        )
        return (
            f"<worksheet name={quoteattr(self.name)}>{title}<table><view><datasources>"
            f'<datasource caption="{t.name}" name="{t.source}" />{parameters}</datasources>{depends}'
            f'<datasource-dependencies datasource="{t.source}">'
            f"{''.join(t.column_xml(c) for c in t.columns)}{t.clicked_xml()}{calcs}"
            f"{''.join(t.instance_xml(r) for r in unique)}</datasource-dependencies>"
            f"{filters}{sorts}{f'<slices>{slices}</slices>' if slices else ''}"
            '<aggregation value="true" /></view><style>'
            f'<style-rule element="axis">{self.axes}</style-rule>'
            f'<style-rule element="pane"><format attr="band-color" scope="rows" value="{self.background}" />'
            f'</style-rule><style-rule element="header">{widths}'
            f'<format attr="band-color" scope="rows" value="{self.background}" />'
            f'<format attr="font-size" value="{self.header_font}" />'
            f'<format attr="color" value="{INK}" /></style-rule>'
            f'<style-rule element="label"><format attr="font-size" value="{self.header_font}" />'
            f'<format attr="color" value="{INK}" /></style-rule>'
            '<style-rule element="field-labels-decoration"><format attr="display" value="false" />'
            f'</style-rule><style-rule element="mark">{self.marks}</style-rule>'
            '<style-rule element="worksheet"><format attr="display-field-labels" scope="rows" '
            'value="false" /><format attr="display-field-labels" scope="cols" value="false" />'
            f'</style-rule><style-rule element="table"><format attr="background-color" '
            f'value="{self.background}" /></style-rule>{off}{self.extra_style}</style>'
            f"<panes>{''.join(p.xml(i) for i, p in enumerate(self.panes))}</panes>"
            f"<rows>{self.rows}</rows><cols>{self.cols}</cols></table>"
            f'<simple-id uuid="{guid("sheet " + self.name)}" /></worksheet>'
        )


@dataclass
class Page:
    name: str
    tab: str
    height: int
    zones: list[str] = field(default_factory=list)
    sheets: list[str] = field(default_factory=list)
    choice: Choice | None = None
    headline: str = ""
    lead: str = ""
    note: str = ""

    def add(self, x, y, w, h, kind="", body="", background="", margin=0, name="", attrs="") -> None:
        if name:
            self.sheets.append(name)
            head = f'name={quoteattr(name)} show-title="false"'
        else:
            head = f'type-v2="{kind}" {attrs}'
        fill = f'<format attr="background-color" value="{background}" />' if background else ""
        self.zones.append(
            f'<zone h="{round(h / self.height * 1e5)}" id="{len(self.zones) + 10}" {head} '
            f'w="{round(w / WIDTH * 1e5)}" x="{round(x / WIDTH * 1e5)}" '
            f'y="{round(y / self.height * 1e5)}">{body}<zone-style>'
            '<format attr="border-style" value="none" /><format attr="border-width" value="0" />'
            f'<format attr="margin" value="{margin}" />{fill}</zone-style></zone>'
        )

    def words(self, x, y, w, h, *runs: str, background="") -> None:
        self.add(x, y, w, h, "text", text(*runs), background)

    def panel(self, x, y, w, h) -> None:
        self.add(x, y, w, h, "empty", background=SHEET)

    def chart(self, name: str, x, y, w, h) -> None:
        self.add(x, y, w, h, name=name, background=STAGE if name in ON_STAGE else SHEET)

    def control(self, choice: Choice, x, y, w, h, mode: str) -> None:
        self.choice = choice
        self.add(
            x,
            y,
            w,
            h,
            "paramctrl",
            attrs=f'mode="{mode}" param="[Parameters].[{choice.id}]"',
            background=SHEET,
        )

    def button(
        self, x, y, w, h, label: str, target: str, current: bool, filled: bool = False
    ) -> None:
        color, fill = (
            (INK, STAGE_GOLD) if filled else ("#ffffff", STAGE) if current else (INK, PAPER)
        )
        self.add(
            x,
            y,
            w,
            h,
            "dashboard-object",
            f"<button action='tabdoc:goto-sheet window-id=&quot;{guid('window ' + target)}&quot;' "
            f'button-type="text"><button-visual-state><caption>{escape(label)}</caption>'
            f'<button-caption-font-style fontcolor="{color}" fontname="Tableau Semibold" fontsize="11" />'
            "</button-visual-state></button>",
            fill,
        )

    def xml(self) -> str:
        depends = ""
        if self.choice:
            depends = (
                '<datasources><datasource name="Parameters" /></datasources>'
                f'<datasource-dependencies datasource="Parameters">{self.choice.xml()}'
                "</datasource-dependencies>"
            )
        size = f'maxheight="{self.height}" maxwidth="{WIDTH}" minheight="{self.height}" minwidth="{WIDTH}"'
        return (
            f'<dashboard name={quoteattr(self.name)}><style><style-rule element="table">'
            f'<format attr="background-color" value="{PAPER}" /></style-rule></style><size {size} />'
            f'{depends}<zones><zone h="100000" id="2" type-v2="layout-basic" w="100000" x="0" y="0">'
            f"{''.join(self.zones)}</zone></zones>"
            f'<simple-id uuid="{guid("page " + self.name)}" /></dashboard>'
        )

    def window(self, first: bool) -> str:
        views = "".join(
            f'<viewpoint name={quoteattr(s)}><zoom type="entire-view" /></viewpoint>'
            for s in self.sheets
        )
        active = ' maximized="true"' if first else ""
        return (
            f'<window class="dashboard"{active} name={quoteattr(self.name)}>'
            f'<viewpoints>{views}</viewpoints><active id="-1" />'
            f'<simple-id uuid="{guid("window " + self.name)}" /></window>'
        )


# ---------------------------------------------------------------- the story

# The part of the map that is drawn, in kilometers, in the same shape as its place on the page.
MAP_WIDTH, MAP_HEIGHT = (-2500, 2380), (-1700, 1490)

TABS = ["The radar", "Who fixes it", "What and where"]
BAND = 138  # height of the words on top
ON_STAGE = {"Radar", "Worse and fixes less", "US map", BY_DEPOSITS, BY_CARDS, NOW, YEARLY}


def start_page(name: str, height: int, headline: str, lead: str) -> Page:
    """The same top on every page: name, page buttons, then the point the page makes."""
    page = Page(name, name, height, headline=headline, lead=lead)
    page.add(0, 0, WIDTH, BAND, "empty", background=PAPER)  # holds the margins in place
    page.words(28, 10, 220, 36, run("Complaint Radar", 13, font="Tableau Semibold"))
    x = 1172
    for target in reversed(TABS):
        wide = 64 + 9 * len(target)
        x -= wide
        page.button(x, 12, wide, 32, target, target, target == name)
        x -= 6
    page.words(28, 56, 1140, 46, run(headline, 22, font="Tableau Semibold"))
    page.words(28, 100, 1140, 34, run(lead, 11, MUTED))
    return page


def end_page(page: Page, note: str, following: str, label: str, period: str) -> None:
    page.note = note
    y = page.height - 88
    sources = (
        f" Sources: CFPB, FDIC and Census Bureau, {period}. A complaint is one customer's account, "
        "not proof of wrongdoing."
    )
    page.words(28, y, 840, 68, run(note + sources, 9, MUTED))
    page.button(932, y + 10, 240, 42, label, following, False, filled=True)


def card(page, box, title, how, chart, head=58, gap=0, buttons=()) -> None:
    """One chart with a title and a line that says how to use it. Buttons sit below the words."""
    x, y, w, h = box
    stage = chart in ON_STAGE
    back, ink, quiet = (STAGE, "#ffffff", SOFT) if stage else (SHEET, INK, MUTED)
    page.add(x, y, w, h, "empty", background=back)
    words = [run(title, 13, ink, "Tableau Semibold"), BREAK, run(how, 10, quiet)]
    page.words(x + 16, y + 10, w - 32, head, *words, background=back)
    for place, button in enumerate(buttons):
        page.chart(button, x + 16 + 154 * place, y + head + 14, 150, 32)
        gap = 40
    # The gap leaves room for a control between the words and the chart.
    page.chart(chart, x + 16, y + head + gap + 14, w - 32, h - head - gap - 28)


def button(option: str, table: Table) -> Sheet:
    """One button of a switch: gold when it is the choice. Clicking it makes it the choice."""
    words = text(
        run(f"<{table.one('On')}>", 10, INK, "Tableau Semibold"),
        run(f"<{table.one('Off')}>", 10, "#ffffff", "Tableau Semibold"),
    )
    return Sheet(
        name=option,
        table=table,
        rows="",
        cols=table.num("One"),
        panes=[
            Pane(
                "Bar",
                color=table.dim("Look"),
                label=table.one("On"),
                more_labels=(table.one("Off"),),
                label_style=f"<customized-label>{words}</customized-label>",
                detail=(table.dim("Option"),),
                style={"mark-labels-show": "true", "mark-labels-cull": "false", "size": "2"},
                cell={"text-align": "center", "vertical-align": "center"},
                tooltip=hint("Click to switch."),
            )
        ],
        axes=axis(table.num("One"), "cols", 0, 1),
        keep=("Option", [option]),
        background=STAGE,
        listens=True,
    )


def dots(
    name, table, color, label, limits, sizes, background, ink, tip, crowded=False, choice=()
) -> Sheet:
    """Dots on two axes, with thin guide lines drawn behind them."""
    (x_low, x_high), (y_low, y_high) = limits
    # Where dots crowd together, a name is left out rather than drawn over another.
    shown = {"mark-labels-show": "true", "mark-labels-cull": "true" if crowded else "false"}
    return Sheet(
        name=name,
        table=table,
        rows=f"({table.num('Line Y')} + {table.num('Y')})",
        cols=table.num("X"),
        panes=[
            Pane("Line", detail=(table.dim("Company"),)),
            Pane(
                "Line",
                detail=(table.dim("Company"),),
                path=table.step("Path"),
                axis_name=table.num("Line Y"),
                style={"mark-color": color, "size": "0.35"},
                tooltip=hint("Click a dot to choose a bank."),
            ),
            Pane(
                "Circle",
                color=table.dim("Look"),
                size=table.num("Complaints"),
                label=label,
                detail=(table.dim("Company"),),
                axis_name=table.num("Y"),
                tips=tuple(ref for _, ref in tip),
                style={"size": sizes, **shown},
                cell={"text-align": "center", "vertical-align": "bottom"},
                label_font={"font-size": "10", "color": ink},
                tooltip=tooltip(
                    table.dim("Company"), ("Complaints:", table.num("Complaints")), *tip
                ),
            ),
        ],
        axes=axis(table.num("Line Y"), "rows", y_low, y_high)
        + axis(table.num("Y"), "rows", y_low, y_high, dual=True)
        + axis(table.num("X"), "cols", x_low, x_high),
        background=background,
        listens=True,
        choice=choice,
    )


def build(tables: dict[str, Table], f: dict[str, str], lists: dict[str, list[str]]):
    everything = choices(
        f["worst"],
        lists["Chosen"],
        lists["Products"],
        f["state"],
        lists["States"],
        lists["Problems"],
    )
    company, product, state, problem, yardstick, view = everything
    radar, field_, chosen = tables["Radar"], tables["Field"], tables["Chosen"]
    months, problems = tables["Months"], tables["Problems"]
    states, us, fixers = tables["States"], tables["Map"], tables["Fixers"]
    shown = {"mark-labels-show": "true", "mark-labels-cull": "false"}
    letters = text(
        run(f"<{us.one('Dark name')}>", 9, font="Tableau Semibold"),
        run(f"<{us.one('Light name')}>", 9, "#ffffff", "Tableau Semibold"),
    )
    state_record = text(
        run(f"<{states.dim('State')}>", 18, font="Tableau Semibold"),
        BREAK,
        run(f"<{states.one('Rate')}>", 12, font="Tableau Semibold"),
        BREAK,
        run(f"<{states.one('Standing')}>", 11, MUTED),
        BREAK,
        run(f"<{states.one('About')}>", 11, MUTED),
    )
    state_tip = tooltip(
        us.dim("State"),
        ("Per 100,000 people:", us.num("Per 100,000")),
        ("Complaints:", us.num("Complaints")),
        ("Change in a year:", us.num("Change")),
        ("Place:", us.num("Place")),
    )
    state_facts = tuple(us.num(c) for c in ("Per 100,000", "Complaints", "Change", "Place"))
    record = text(
        run(f"<{chosen.dim('Company')}>", 20, font="Tableau Semibold"),
        BREAK,
        run(f"<{chosen.one('Place')}>", 12, font="Tableau Semibold"),
        BREAK,
        run(f"<{chosen.one('Rate')}>", 11, MUTED),
        BREAK,
        run(f"<{chosen.one('Trend')}>", 11, MUTED),
        BREAK,
        run(f"<{chosen.one('Fixes')}>", 11, MUTED),
    )

    sheets = [
        dots(
            "Radar",
            radar,
            RING,
            radar.dim("Company"),
            ((-1.12, 1.12), (-1.08, 1.08)),
            "2.4",
            STAGE,
            "#ffffff",
            [
                ("Per $1 billion:", radar.num("Rate")),
                ("Place by count:", radar.num("Place by count")),
                ("Place for its size:", radar.num("Place for size")),
            ],
            choice=(("Yardstick", yardstick),),
        ),
        *(button(option, tables["Switch"]) for option in (BY_DEPOSITS, BY_CARDS, NOW, YEARLY)),
        Sheet(
            name="Its record",
            table=chosen,
            rows="",
            cols="",
            panes=[
                Pane(
                    "Text",
                    label=chosen.dim("Company"),
                    more_labels=tuple(chosen.one(c) for c in ("Place", "Rate", "Trend", "Fixes")),
                    label_style=f"<customized-label>{record}</customized-label>",
                    style=shown,
                    cell={"text-align": "left", "vertical-align": "top"},
                )
            ],
            choice=(("Company", company), ("Yardstick", yardstick)),
        ),
        Sheet(
            name="Its months",
            table=months,
            rows=months.num("Complaints"),
            cols=months.step("Month"),
            panes=[
                Pane(
                    "Bar",
                    color=months.dim("Kind"),
                    tips=(months.num("Expected"),),
                    style={"size": "0.9"},
                    tooltip=tooltip(
                        months.step("Month"),
                        ("Complaints:", months.num("Complaints")),
                        ("Expected:", months.num("Expected")),
                    ),
                )
            ],
            axes=axis(months.num("Complaints"), "rows", show=True)
            + axis(months.step("Month"), "cols", show=True),
            choice=(("Company", company),),
        ),
        dots(
            "Worse and fixes less",
            field_,
            RING,
            field_.one("Name"),
            ((-0.14, 0.86), (-0.02, 0.5)),
            "2.2",
            STAGE,
            "#ffffff",
            [("Change in a year:", field_.num("X")), ("Ended with a fix:", field_.num("Y"))],
            crowded=True,
        ),
        Sheet(
            name="Its problems",
            table=problems,
            rows=problems.dim("Product"),
            cols=problems.num("Complaints"),
            panes=[
                Pane(
                    "Bar",
                    color=problems.dim("Look"),
                    label=problems.one("Label"),
                    tips=(problems.num("Fixed"),),
                    style={**shown, "size": "1.1"},
                    label_font={"font-size": "10"},
                    tooltip=tooltip(
                        problems.dim("Product"),
                        ("Complaints:", problems.num("Complaints")),
                        ("Ended with a fix:", problems.num("Fixed")),
                    ),
                )
            ],
            axes=axis(problems.num("Complaints"), "cols"),
            choice=(("Company", company),),
            listens=True,
            at_most=("Place", 5),
            name_width=150,
            sorts=[(problems.dim("Product"), problems.num("Complaints"), "DESC")],
        ),
        Sheet(
            name="Who fixes it best",
            table=fixers,
            rows=fixers.num("Row"),
            cols=fixers.num("Fixed"),
            panes=[
                Pane(
                    "Circle",
                    color=fixers.dim("Look"),
                    label=fixers.one("Name"),
                    detail=(fixers.dim("Company"),),
                    tips=(fixers.num("Complaints"),),
                    style={**shown, "size": "1.3"},
                    cell={"text-align": "center", "vertical-align": "bottom"},
                    label_font={"font-size": "10"},
                    tooltip=tooltip(
                        fixers.dim("Company"),
                        ("Ended with a fix:", fixers.num("Fixed")),
                        ("Complaints:", fixers.num("Complaints")),
                    ),
                )
            ],
            axes=axis(fixers.num("Row"), "rows", -2.4, 1.6)
            + axis(fixers.num("Fixed"), "cols", -0.04, 0.8, show=True),
            choice=(("Product", problem),),
            listens=True,
        ),
        Sheet(
            name="US map",
            table=us,
            rows=f"({us.num('Y')} + {us.num('Line Y')})",
            cols=us.num("X"),
            panes=[
                Pane("Polygon", detail=(us.dim("State"), us.dim("Piece"))),
                Pane(
                    "Polygon",
                    color=us.num("Value"),
                    detail=(us.dim("State"), us.dim("Piece")),
                    path=us.step("Path"),
                    tips=state_facts,
                    axis_name=us.num("Y"),
                    tooltip=state_tip,
                ),
                Pane(
                    "Line",
                    color=us.dim("Look"),
                    label=us.one("Dark name"),
                    more_labels=(us.one("Light name"),),
                    label_style=f"<customized-label>{letters}</customized-label>",
                    detail=(us.dim("State"), us.dim("Piece")),
                    path=us.step("Path"),
                    tips=state_facts,
                    axis_name=us.num("Line Y"),
                    style={**shown, "size": "0.25"},
                    cell={"text-align": "center", "vertical-align": "center"},
                    tooltip=state_tip,
                ),
            ],
            marks=ramp(us.num("Value")),
            axes=axis(us.num("Y"), "rows", *MAP_HEIGHT)
            + axis(us.num("Line Y"), "rows", *MAP_HEIGHT, dual=True)
            + axis(us.num("X"), "cols", *MAP_WIDTH),
            choice=(("Product", product), ("View", view)),
            background=STAGE,
            listens=True,
        ),
        Sheet(
            name="State record",
            table=states,
            rows="",
            cols="",
            panes=[
                Pane(
                    "Text",
                    label=states.dim("State"),
                    more_labels=tuple(states.one(c) for c in ("Rate", "Standing", "About")),
                    label_style=f"<customized-label>{state_record}</customized-label>",
                    style=shown,
                    cell={"text-align": "left", "vertical-align": "top"},
                )
            ],
            choice=(("State", state), ("Product", product)),
        ),
        Sheet(
            name="State problems",
            table=states,
            rows=states.dim("Product"),
            cols=states.num("Per 100,000"),
            panes=[
                Pane(
                    "Bar",
                    color=states.dim("Look"),
                    label=states.one("Label"),
                    tips=tuple(states.num(c) for c in ("Nation", "Complaints", "Change", "Place")),
                    style={**shown, "size": "1.1"},
                    label_font={"font-size": "10"},
                    tooltip=tooltip(
                        states.dim("Product"),
                        ("Per 100,000 people:", states.num("Per 100,000")),
                        ("The whole country:", states.num("Nation")),
                        ("Complaints:", states.num("Complaints")),
                        ("Change in a year:", states.num("Change")),
                        ("Place among states:", states.num("Place")),
                    ),
                )
            ],
            axes=axis(states.num("Per 100,000"), "cols"),
            choice=(("State", state),),
            listens=True,
            name_width=154,
            sorts=[(states.dim("Product"), states.num("Complaints"), "DESC")],
        ),
    ]

    left, right, top = (28, 660), (704, 468), BAND + 8

    one = start_page(
        "The radar",
        960,
        "The biggest pile is not the biggest problem",
        f"By count, {f['drop']} is {f['drop_count']}. For its size it is {f['drop_size']}, and "
        f"{f['top']} climbs from {f['top_count']} to 1st.",
    )
    card(
        one,
        (left[0], top, left[1], 684),
        "Who stands out for their size",
        "The closer to the center, the more complaints per $1 billion. Click a bank, or weigh them differently.",
        "Radar",
        buttons=(BY_DEPOSITS, BY_CARDS),
    )
    one.panel(right[0], top, right[1], 158)
    one.chart("Its record", right[0] + 16, top + 14, 262, 136)
    # Tableau squeezes a control that overlaps anything, so each has a place of its own.
    one.control(company, 988, top + 14, 168, 46, "compact")
    card(
        one,
        (right[0], top + 174, right[1], 510),
        "Its complaints, month by month",
        "Coral marks an unusual jump. Credit reporting is left out.",
        "Its months",
    )
    end_page(
        one,
        "Card lenders such as Bread Financial hold few deposits for their number of customers, "
        "which pulls them toward the center. Weighing by card lending is fairer to them.",
        "Who fixes it",
        "Next: who fixes it",
        f["period"],
    )

    two = start_page(
        "Who fixes it",
        960,
        f"{f['worry_count']} banks are getting worse and fixing less",
        f"{f['worry']} rise faster than the middle bank, and give money back less often.",
    )
    card(
        two,
        (left[0], top, left[1], 684),
        "Further right is getting worse. Lower down is fixing less",
        "The lines are the middle bank. Coral is worse on both. Click a bank.",
        "Worse and fixes less",
    )
    card(
        two,
        (right[0], top, right[1], 420),
        "Why: what the chosen bank's customers report",
        f"Everywhere, {f['mortgage_fixed']} of mortgage complaints are fixed and {f['card_fixed']} about "
        "credit cards. Coral is under 10%. Click one.",
        "Its problems",
        head=78,
        gap=56,
    )
    two.control(company, right[0] + 16, top + 92, 260, 46, "compact")
    card(
        two,
        (right[0], top + 436, right[1], 248),
        "How often every bank fixes the gold problem",
        "Further right fixes more. Gold is the chosen bank. Click another.",
        "Who fixes it best",
    )
    end_page(
        two,
        "A fix means the company closed the complaint with money or another remedy. The data does "
        "not say how many days a reply took.",
        "What and where",
        "Next: what and where",
        f["period"],
    )

    three = start_page(
        "What and where",
        860,
        f"Per person, {f['state']} files {f['ratio']} times as many as {f['state_low']}",
        f"{f['state_rate']} per 100,000 people, against {f['state_low_rate']}. {f['state_next']} come next.",
    )
    card(
        three,
        (28, top, 752, 596),
        "Where complaints come from",
        "Brighter is more per 100,000 people, or a bigger rise. Click a state.",
        "US map",
        buttons=(NOW, YEARLY),
    )
    three.panel(796, top, 376, 128)
    three.chart("State record", 812, top + 12, 212, 108)
    three.control(state, 1028, top + 12, 132, 46, "compact")
    card(
        three,
        (796, top + 144, 376, 452),
        "Its problems, against the whole country",
        "Per 100,000 people. Coral is above the country. Click one to recolor the map.",
        "State problems",
        head=74,
    )
    end_page(
        three,
        "Counts every company, not only the large banks. Credit reporting is left out, because it "
        "is far larger than everything else together. Alaska is drawn smaller than its real size.",
        "The radar",
        "Back to the radar",
        f["period"],
    )
    links = [
        Link("The radar", "Radar", radar.dim("Company"), company),
        Link("Who fixes it", "Worse and fixes less", field_.dim("Company"), company),
        Link("What and where", "State problems", states.dim("Product"), product),
        Link("What and where", "US map", us.dim("State"), state),
        *(Link("What and where", o, tables["Switch"].dim("Option"), view) for o in (NOW, YEARLY)),
        *(
            Link("The radar", o, tables["Switch"].dim("Option"), yardstick)
            for o in (BY_DEPOSITS, BY_CARDS)
        ),
        Link("Who fixes it", "Its problems", problems.dim("Product"), problem),
        Link("Who fixes it", "Who fixes it best", fixers.dim("Company"), company),
    ]
    return everything, sheets, [one, two, three], links


def datasource_xml(table: Table, types: dict[str, str]) -> str:
    key = uuid.uuid5(uuid.NAMESPACE_URL, table.name).hex
    link, obj = f"hyper.{key[:28]}", f"Extract_{key.upper()}"
    records = ""
    for i, (column, kind) in enumerate(table.columns.items()):
        remote = types[column]
        how = "Sum" if kind in ("integer", "real") else "Year" if kind == "date" else "Count"
        records += (
            f'<metadata-record class="column"><remote-name>{column}</remote-name><remote-type>{remote}'
            f"</remote-type><local-name>[{column}]</local-name><parent-name>[Extract]</parent-name>"
            f"<remote-alias>{column}</remote-alias><ordinal>{i}</ordinal><local-type>{kind}</local-type>"
            f"<aggregation>{how}</aggregation><contains-null>true</contains-null>"
            f"<object-id>[{obj}]</object-id></metadata-record>"
        )
    color_rules = "".join(palette(f"[none:{c}:nk]", colors) for c, colors in table.colors.items())
    if color_rules:
        color_rules = f'<style><style-rule element="mark">{color_rules}</style-rule></style>'
    instances = "".join(table.instance_xml(table.dim(c)) for c in table.colors)
    used = listened_to(table.clicked)
    listens = (
        '<datasource-dependencies datasource="Parameters">'
        f"{''.join(c.xml(with_members=False) for c in used)}</datasource-dependencies>"
        if used
        else ""
    )
    relation = (
        f'<relation connection="{link}" name="Extract" table="[Extract].[Extract]" type="table" />'
    )
    return (
        f'<datasource caption="{table.name}" inline="true" name="{table.source}" version="18.1">'
        '<connection class="federated"><named-connections>'
        f'<named-connection caption="{table.name}" name="{link}"><connection authentication="auth-none" '
        f'author-locale="en_US" class="hyper" dbname="Data/tableau/{table.name}.hyper" '
        'default-settings="yes" server="" sslmode="" username="tableau_internal_user" '
        f'workgroup-auth-mode="as-is" /></named-connection></named-connections>{relation}'
        f'<metadata-records>{records}</metadata-records></connection><aliases enabled="yes" />'
        f"{''.join(table.column_xml(c) for c in table.columns)}"
        f'<column caption="Extract" datatype="table" name="[__tableau_internal_object_id__].[{obj}]" '
        f'role="measure" type="quantitative" />{table.clicked_xml()}{instances}'
        '<layout dim-ordering="alphabetic" measure-ordering="alphabetic" show-structure="true" />'
        f"{color_rules}{listens}"
        f'<object-graph><objects><object caption="Extract" id="{obj}"><properties context="">{relation}'
        "</properties></object></objects></object-graph></datasource>"
    )


# The panels around a chart's own sheet, as Tableau writes them.
CARDS = (
    '<cards><edge name="left"><strip size="160"><card type="pages" /><card type="filters" />'
    '<card type="marks" /></strip></edge><edge name="top"><strip size="2147483647">'
    '<card type="columns" /></strip><strip size="2147483647"><card type="rows" /></strip>'
    '<strip size="31"><card type="title" /></strip></edge></cards>'
)


def workbook_xml(tables, types, parameters, sheets, pages, links) -> str:
    sheet_windows = "".join(
        f'<window class="worksheet" hidden="true" name={quoteattr(s.name)}>{CARDS}<simple-id uuid="{guid("window " + s.name)}" />'
        "</window>"
        for s in sheets
    )
    return (
        "<?xml version='1.0' encoding='utf-8' ?>\n"
        '<workbook original-version="18.1" source-build="2026.3.2 (20263.26.1120.1648)" '
        'source-platform="mac" version="18.1"><document-format-change-manifest>'
        "<AnimationOnByDefault /><BasicButtonObject /><BasicButtonObjectTextSupport /><MarkAnimation /><ObjectModelEncapsulateLegacy /><ObjectModelTableType /><ParameterAction />"
        "<SchemaViewerObjectModel /><SheetIdentifierTracking /><SortTagCleanup />"
        "<WindowsPersistSimpleIdentifiers /></document-format-change-manifest><datasources>"
        '<datasource hasconnection="false" inline="true" name="Parameters" version="18.1">'
        f'<aliases enabled="yes" />{"".join(c.xml() for c in parameters)}</datasource>'
        f"{''.join(datasource_xml(t, types[t.name]) for t in tables.values())}</datasources>"
        f"<actions>{''.join(link.xml(i + 1) for i, link in enumerate(links))}</actions>"
        f"<worksheets>{''.join(s.xml() for s in sheets)}</worksheets>"
        f"<dashboards>{''.join(p.xml() for p in pages)}</dashboards>"
        f"<windows>{''.join(p.window(i == 0) for i, p in enumerate(pages))}{sheet_windows}</windows>"
        "</workbook>"
    )


def main() -> None:
    tables: dict[str, Table] = {}
    types: dict[str, dict[str, str]] = {}
    with (
        tempfile.TemporaryDirectory() as folder,
        duckdb.connect() as con,
        HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hyper,
    ):
        work = Path(folder)
        facts = prepare(con)
        for name in TABLES:
            con.execute(f"""COPY "{name}" TO '{work / name}.parquet' (FORMAT parquet)""")
            described = con.execute(f'DESCRIBE "{name}"').fetchall()
            kinds = {c: SQL_TYPES.get(t, ("integer", "20")) for c, t, *_ in described}
            tables[name] = Table(
                name,
                {c: k[0] for c, k in kinds.items()},
                COLORS.get(name, {}),
                CLICKED.get(name, {}),
            )
            types[name] = {c: k[1] for c, k in kinds.items()}
            columns = ", ".join(
                f'CAST("{c}" AS DOUBLE PRECISION) AS "{c}"'
                if k[0] == "real"
                else f'CAST("{c}" AS BIGINT) AS "{c}"'
                if k[0] == "integer"
                else f'"{c}"'
                for c, k in kinds.items()
            )
            with Connection(
                hyper.endpoint, work / f"{name}.hyper", CreateMode.CREATE_AND_REPLACE
            ) as out:
                out.execute_command('CREATE SCHEMA "Extract"')
                source = escape_string_literal(str(work / f"{name}.parquet"))
                out.execute_command(
                    f'CREATE TABLE "Extract"."Extract" AS (SELECT {columns} FROM external({source}))'
                )
        lists = {
            name: [r[0] for r in con.execute(sql).fetchall()]
            for name, sql in {
                "Chosen": 'SELECT "Company" FROM "Chosen" ORDER BY 1',
                "Products": f"""SELECT DISTINCT "Product" FROM "States"
                                WHERE "Product" <> '{EVERYTHING}' ORDER BY 1""",
                "States": 'SELECT DISTINCT "State" FROM "States" ORDER BY 1',
                "Problems": 'SELECT DISTINCT "Product" FROM "Problems" ORDER BY 1',
            }.items()
        }
        parameters, sheets, pages, links = build(tables, facts, lists)
        website = for_website(con)
        with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr(
                "Complaint Radar.twb",
                workbook_xml(tables, types, parameters, sheets, pages, links),
            )
            for name in TABLES:
                bundle.write(work / f"{name}.hyper", f"Data/tableau/{name}.hyper")
    described_pages = [
        {
            "slug": p.name.lower().replace(" ", "-"),
            "name": p.name,
            "view": p.name.replace(" ", ""),
            "height": p.height,
            "headline": p.headline,
            "lead": p.lead,
            "note": p.note.split(" Ask your own")[0],  # the website has its own ask box
        }
        for p in pages
    ]
    # What the dashboard should open with, even if it was published after someone clicked around.
    start = {c.caption: c.value for c in parameters}
    FOR_WEBSITE.write_text(
        json.dumps(
            {"period": facts["period"], "start": start, "pages": described_pages, **website},
            indent=1,
        )
        + "\n"
    )
    print(f"{OUTPUT.name}: {len(pages)} pages, {len(sheets)} sheets")
    for key, value in facts.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
