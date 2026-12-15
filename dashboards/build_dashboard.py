# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=1.4", "tableauhyperapi>=0.0.27579"]
# ///
# ruff: noqa: E501 (the workbook is XML, and breaking its lines makes it harder to read)
"""Build the five-page Tableau dashboard: its data files and the workbook itself.

Reads data/tableau/mart_*.parquet (copied from the S3 bucket) and writes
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

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "tableau"
BEARINGS = ROOT / "website" / "src" / "bearings.json"  # shared with the website's radar
OUTPUT = DATA / "Complaint Radar.twbx"
FOR_WEBSITE = ROOT / "website" / "src" / "dashboard.json"

# Each color has one job, here and on the website: coral is a problem, blue is ordinary data,
# gold is the current choice, and slate is context.
INK, MUTED, PAPER, SHEET = "#101b3b", "#56617d", "#f3f5fa", "#ffffff"
NAVY, RING, GOLD = "#101b3b", "#3a4a78", "#f2b632"
BLUE, CORAL, SLATE, PALE = "#2f6bd8", "#e0484f", "#7c88a6", "#b9c3d9"
RAMP = ["#eef2fb", "#bccdf2", "#7c9fe7", "#2f6bd8", "#13244f"]
COOL_TO_WARM = ["#2f6bd8", "#a6bff0", "#f1f3f8", "#f3a8ab", "#d1343c"]

ALL = "all_per_billion_deposits"
BY_COUNT, FOR_SIZE = "By complaint count", "For its size"
MERGED = " (with Mr. Cooper)"
NO_CREDIT = "All except credit reporting"
WIDTH = 1200

# Where each state sits when every state is drawn the same size: (column, row).
STATE_TILES = {
    "AK": (0, 0), "ME": (11, 0), "VT": (10, 1), "NH": (11, 1),
    "WA": (1, 2), "ID": (2, 2), "MT": (3, 2), "ND": (4, 2), "MN": (5, 2), "IL": (6, 2),
    "WI": (7, 2), "MI": (8, 2), "NY": (9, 2), "RI": (10, 2), "MA": (11, 2),
    "OR": (1, 3), "NV": (2, 3), "WY": (3, 3), "SD": (4, 3), "IA": (5, 3), "IN": (6, 3),
    "OH": (7, 3), "PA": (8, 3), "NJ": (9, 3), "CT": (10, 3),
    "CA": (1, 4), "UT": (2, 4), "CO": (3, 4), "NE": (4, 4), "MO": (5, 4), "KY": (6, 4),
    "WV": (7, 4), "VA": (8, 4), "MD": (9, 4), "DE": (10, 4),
    "AZ": (2, 5), "NM": (3, 5), "KS": (4, 5), "AR": (5, 5), "TN": (6, 5), "NC": (7, 5),
    "SC": (8, 5), "DC": (9, 5),
    "OK": (4, 6), "LA": (5, 6), "MS": (6, 6), "AL": (7, 6), "GA": (8, 6),
    "HI": (0, 7), "TX": (4, 7), "FL": (9, 7), "PR": (11, 7),
}  # fmt: skip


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
    con.execute("CREATE TABLE tiles (code VARCHAR, col INTEGER, row_number INTEGER)")
    con.executemany(
        "INSERT INTO tiles VALUES (?, ?, ?)", [(c, *at) for c, at in STATE_TILES.items()]
    )
    con.execute(f"""
        CREATE TABLE ranked AS
        SELECT company, complaints, prior_complaints, complaint_rate AS rate,
               prior_complaint_rate AS prior_rate, rate_change_pct / 100 AS change,
               size_units, rank_highest_rate AS size_rank,
               row_number() OVER (ORDER BY complaints DESC, company) AS count_rank,
               count(*) OVER () AS companies, period_start, period_end
        FROM {mart("company_rankings")}
        WHERE measure = '{ALL}' AND rank_highest_rate IS NOT NULL
    """)
    missing = con.execute(
        "SELECT company FROM ranked ANTI JOIN bearings USING (company)"
    ).fetchall()
    if missing:
        raise SystemExit(f"Add these companies to {BEARINGS.name}: {missing}")

    # Distance from the center grows with the square root of the rank, so blips spread evenly.
    con.execute(f"""
        CREATE TABLE "Radar" AS
        WITH views AS (
            SELECT *, '{BY_COUNT}' AS view, count_rank AS place FROM ranked
            UNION ALL SELECT *, '{FOR_SIZE}', size_rank FROM ranked
        )
        SELECT company AS "Company", view AS "View", 0 AS "Path", place AS "Place",
               sqrt((place - 0.5) / companies) * cos(radians(degrees)) AS "X",
               sqrt((place - 0.5) / companies) * sin(radians(degrees)) AS "Y",
               99.0 AS "Ring Y", complaints AS "Complaints", rate AS "Rate",
               count_rank AS "Place by count", size_rank AS "Place for size",
               CASE WHEN place <= 5 THEN 'Top 5' WHEN place <= 10 THEN '6 to 10' ELSE 'Others' END
                   AS "Band"
        FROM views JOIN bearings USING (company)
        UNION ALL
        SELECT 'Ring ' || ring, view, step, NULL, sqrt(ring / companies) * cos(radians(step * 3)),
               99.0, sqrt(ring / companies) * sin(radians(step * 3)), 1, NULL, NULL, NULL, 'Ring'
        FROM (SELECT DISTINCT companies FROM ranked), (VALUES (5), (10), (15), (23)) AS r(ring),
             (VALUES ('{BY_COUNT}'), ('{FOR_SIZE}')) AS v(view), range(0, 121) AS s(step)
    """)
    con.execute("""
        CREATE TABLE "Places" AS
        SELECT company AS "Company", x::DOUBLE AS "Across", -place::DOUBLE AS "Height",
               CAST(place AS VARCHAR) || '  ' || company AS "Label",
               CASE WHEN count_rank - size_rank >= 5 THEN 'Worse than its count suggests'
                    WHEN size_rank - count_rank >= 5 THEN 'Better than its count suggests'
                    ELSE 'About the same' END AS "Move",
               complaints AS "Complaints", rate AS "Rate"
        FROM (SELECT *, unnest([0, 0.06]) AS x, count_rank AS place FROM ranked
              UNION ALL SELECT *, unnest([0.94, 1]), size_rank FROM ranked)
    """)
    con.execute("""
        CREATE TABLE "Sizes" AS
        SELECT company AS "Company", complaints AS "Complaints", size_units AS "Deposits",
               rate AS "Rate",
               CASE WHEN count_rank - size_rank >= 5 THEN 'Worse than its count suggests'
                    WHEN size_rank - count_rank >= 5 THEN 'Better than its count suggests'
                    ELSE 'About the same' END AS "Move"
        FROM ranked
    """)
    con.execute(f"""
        CREATE TABLE "Trend" AS
        SELECT month_received AS "Month", sum(complaints)::BIGINT AS "Complaints"
        FROM {mart("company_jumps")}
        WHERE month_received BETWEEN DATE '2022-01-01' AND (SELECT any_value(period_end) FROM ranked)
        GROUP BY ALL
    """)
    con.execute(f"""
        CREATE TABLE "Kinds" AS
        SELECT {SHORT} AS "Product", n::BIGINT AS "Complaints",
               prior::BIGINT AS "Complaints year before", n / prior - 1 AS "Change",
               CASE WHEN n > prior THEN 'Grew' ELSE 'Fell' END AS "Direction"
        FROM (
            SELECT product_category,
                   sum(complaints) FILTER (month_received >= period_start) AS n,
                   sum(complaints) FILTER (month_received < period_start) AS prior
            FROM {mart("company_monthly")}, (SELECT DISTINCT period_start, period_end FROM ranked)
            WHERE month_received BETWEEN period_start - INTERVAL 12 MONTH AND period_end
            GROUP BY ALL
        )
        WHERE prior >= 500
    """)
    con.execute(f"""
        CREATE TABLE "Fixes" AS
        WITH yearly AS (
            SELECT company, year(month_received) AS year, sum(closed_with_relief) AS fixed,
                   sum(closed_complaints) AS closed
            FROM {mart("company_monthly")}
            WHERE month_received BETWEEN DATE '2018-01-01' AND (SELECT any_value(period_end) FROM ranked)
            GROUP BY ALL
        ), listed AS (
            SELECT * FROM yearly
            UNION ALL SELECT 'All companies', year, sum(fixed), sum(closed) FROM yearly GROUP BY ALL
        )
        SELECT company AS "Company", make_date(year, 1, 1) AS "Year", fixed / closed AS "Fixed"
        FROM listed WHERE closed >= 50
    """)
    con.execute("""
        CREATE TABLE "Change" AS
        SELECT company AS "Company", period AS "Period", value AS "Rate", value AS "Rate line",
               change AS "Change", printf('%+.0f%%', change * 100) AS "Change text",
               CASE WHEN period = 'Year before' THEN 'Year before'
                    WHEN change > 0 THEN 'Now, higher' ELSE 'Now, lower' END AS "State"
        FROM (SELECT *, 'Year before' AS period, prior_rate AS value FROM ranked
              UNION ALL SELECT *, 'Now', rate FROM ranked)
    """)
    con.execute(f"""
        CREATE TABLE "Months" AS
        SELECT company AS "Company", month_received AS "Month", complaints AS "Complaints",
               expected_complaints AS "Expected",
               complaints / avg(complaints) OVER (PARTITION BY company) AS "Against its average",
               CASE WHEN is_jump THEN 'Unusual jump' ELSE 'Usual' END AS "Kind",
               CASE WHEN is_jump THEN '●' ELSE '' END AS "Jump mark",
               sum(complaints) OVER (PARTITION BY company) AS "Company total"
        FROM {mart("company_jumps")}
        WHERE month_received BETWEEN DATE '2022-01-01' AND (SELECT any_value(period_end) FROM ranked)
    """)
    con.execute(f"""
        CREATE TABLE "Products" AS
        WITH latest AS (
            SELECT company, sum(complaints) AS n,
                   CASE WHEN product_category IN ('Prepaid card', 'Debt or credit management',
                        'Payday, title or personal loan') THEN 'Other'
                        WHEN product_category = 'Money transfer or virtual currency' THEN 'Money transfer'
                        WHEN product_category = 'Checking or savings account' THEN 'Checking, savings'
                        WHEN product_category = 'Vehicle loan or lease' THEN 'Vehicle loan'
                        ELSE product_category END AS product
            FROM {mart("company_monthly")}, (SELECT DISTINCT period_start, period_end FROM ranked)
            WHERE month_received BETWEEN period_start AND period_end
            GROUP BY ALL
        ), grid AS (
            SELECT company, product FROM (SELECT DISTINCT company FROM latest),
                                         (SELECT DISTINCT product FROM latest)
        )
        SELECT company AS "Company", product AS "Product", coalesce(n, 0)::BIGINT AS "Complaints",
               coalesce(n, 0) / sum(n) OVER (PARTITION BY company) AS "Share",
               (sum(n) OVER (PARTITION BY company))::BIGINT AS "Company total",
               CASE WHEN product = 'Other' THEN 0
                    ELSE (sum(n) OVER (PARTITION BY product))::BIGINT END AS "Product total"
        FROM grid LEFT JOIN latest USING (company, product)
    """)
    con.execute(f"""
        CREATE TABLE "Answers" AS
        SELECT company AS "Company", complaints AS "Complaints", relief_pct / 100 AS "Relief",
               on_time_pct / 100 AS "On time",
               CASE WHEN relief_pct >= 30 THEN 'High' WHEN relief_pct < 5 THEN 'Low'
                    ELSE 'Middle' END AS "Level"
        FROM {mart("company_responses")}
    """)
    con.execute(f"""
        CREATE TABLE "States" AS
        WITH source AS (
            SELECT state_name, state_code, population, product_category AS product, complaints AS n,
                   prior_complaints AS prior
            FROM {mart("state_rates")}
        ), choices AS (
            SELECT * FROM source
            UNION ALL SELECT state_name, state_code, any_value(population), '{NO_CREDIT}', sum(n),
                             sum(prior)
                      FROM source WHERE product <> 'Credit reporting' GROUP BY ALL
            UNION ALL SELECT state_name, state_code, any_value(population), 'All products', sum(n),
                             sum(prior)
                      FROM source GROUP BY ALL
        ), placed AS (
            SELECT *, row_number() OVER (PARTITION BY product ORDER BY n / population DESC) AS place,
                   CASE WHEN prior >= 100 THEN n / prior - 1 END AS change
            FROM choices
        )
        SELECT state_name AS "State", state_code AS "Code", product AS "Product",
               n::BIGINT AS "Complaints", prior::BIGINT AS "Complaints year before",
               n / population * 100000 AS "Per 100,000", change AS "Change",
               col::DOUBLE AS "Column", -row_number::DOUBLE AS "Row", place AS "Place",
               CASE WHEN change IS NULL THEN 99 ELSE
                    row_number() OVER (PARTITION BY product ORDER BY change DESC NULLS LAST) END
                   AS "Growth place",
               CASE WHEN place <= 5 THEN 'Top 5' ELSE 'Others' END AS "Band",
               CASE WHEN change > 0 THEN 'Grew' ELSE 'Fell' END AS "Direction"
        FROM placed JOIN tiles ON code = state_code
    """)
    con.execute(f"""
        CREATE TABLE "Nation" AS
        SELECT {SHORT} AS "Product", sum(complaints)::BIGINT AS "Complaints",
               sum(complaints) / sum(population) * 100000 AS "Per 100,000",
               sum(complaints) / sum(prior_complaints) - 1 AS "Change"
        FROM {mart("state_rates")} WHERE product_category <> 'Credit reporting'
        GROUP BY ALL
    """)
    con.execute(f"""
        CREATE TABLE "Records" AS
        SELECT company AS "Company",
               CASE measure WHEN '{ALL}' THEN 'All complaints'
                    WHEN 'checking_per_billion_deposits' THEN 'Checking, savings'
                    ELSE 'Mortgages' END AS "Measure",
               coalesce('#' || rank_highest_rate || ' of ' ||
                        count(rank_highest_rate) OVER (PARTITION BY measure), 'Not ranked')
                   AS "Place",
               CASE WHEN rank_highest_rate IS NULL THEN not_ranked_reason
                    ELSE printf('%.1f %s, %s%.0f%% in a year', complaint_rate,
                         CASE WHEN measure LIKE 'mortgage%' THEN 'per 1,000 loans made'
                              ELSE 'per $1B in deposits' END,
                         CASE WHEN rate_change_pct >= 0 THEN 'up ' ELSE 'down ' END,
                         abs(rate_change_pct)) END AS "Detail",
               CASE measure WHEN '{ALL}' THEN 1 WHEN 'checking_per_billion_deposits' THEN 2
                    ELSE 3 END AS "Order"
        FROM {mart("company_rankings")}
    """)
    return figures(con)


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
    top = one("SELECT company, count_rank, rate FROM ranked WHERE size_rank = 1")
    fastest = one("SELECT company, change, prior_rate, rate FROM ranked ORDER BY change DESC")
    falling = [r[0] for r in con.execute("SELECT company FROM ranked WHERE change <= 0").fetchall()]
    relief = one('SELECT "Company", "Relief" FROM "Answers" ORDER BY "Relief" DESC')
    late = one('SELECT "Company", "On time" FROM "Answers" ORDER BY "On time"')
    prompt, answering = one('SELECT count(*) FILTER ("On time" >= 0.99), count(*) FROM "Answers"')
    state = con.execute(
        f"""SELECT "State", "Per 100,000" FROM "States" WHERE "Product" = '{NO_CREDIT}'
            ORDER BY "Place" LIMIT 3"""
    ).fetchall()
    credit = one(
        """SELECT sum("Complaints") FILTER ("Product" = 'Credit reporting')
                  / sum("Complaints") FILTER ("Product" = 'All products') FROM "States" """
    )
    total, median = one("SELECT sum(complaints), median(rate) FROM ranked")
    explained = one("SELECT corr(ln(complaints), ln(size_units)) ^ 2 FROM ranked")
    fixed, fix_median = one(
        f"""SELECT sum(relief_pct * closed_complaints) / sum(closed_complaints) / 100,
                   median(relief_pct) / 100 FROM {mart("company_responses")}"""
    )
    first, last = one(
        """SELECT avg("Complaints") FILTER ("Month" < DATE '2022-04-01'),
                  avg("Complaints") FILTER ("Month" > (SELECT max("Month") FROM "Trend")
                                            - INTERVAL 3 MONTH) FROM "Trend" """
    )
    spike, spiking = one(
        """SELECT "Month", count(*) FILTER ("Kind" = 'Unusual jump') FROM "Months"
           GROUP BY "Month" ORDER BY sum("Complaints") DESC"""
    )
    then, now = one(
        """SELECT max("Fixed") FILTER (year("Year") = 2018), max("Fixed") FILTER (year("Year") = 2026)
           FROM "Fixes" WHERE "Company" = 'All companies' """
    )
    kind = one('SELECT "Product" FROM "Kinds" ORDER BY "Change" DESC')
    credit_rate = one(
        f"""SELECT sum(complaints) / sum(population) * 100000 FROM {mart("state_rates")}
            WHERE product_category = 'Credit reporting' """
    )
    return {
        "total": f"{total:,.0f}",
        "median": f"{median:.1f}",
        "explained": f"{explained[0]:.0%}",
        "fixed": f"{fixed:.0%}",
        "fix_median": f"{fix_median:.0%}",
        "spike": f"{spike:%B %Y}",
        "spiking": str(spiking),
        "times": f"{last / first:.1f}",
        "fixed_then": f"{then:.0%}",
        "fixed_now": f"{now:.0%}",
        "kind": kind[0],
        "credit_rate": f"{credit_rate[0]:,.0f}",
        "period": f"{start:%B %Y} to {end:%B %Y}",
        "companies": str(companies),
        "drop": drop[0], "drop_count": ordinal(drop[1]), "drop_size": ordinal(drop[2]),
        "top": top[0], "top_count": ordinal(top[1]), "top_rate": f"{top[2]:,.0f}",
        "rising": str(companies - len(falling)), "falling": " and ".join(falling),
        "fastest": fastest[0], "fastest_change": f"{fastest[1]:.0%}",
        "fastest_before": f"{fastest[2]:.1f}", "fastest_now": f"{fastest[3]:.1f}",
        "relief": relief[0], "relief_share": f"{relief[1]:.0%}",
        "late": late[0], "late_share": f"{late[1]:.0%}",
        "prompt": str(prompt), "answering": str(answering),
        "state": state[0][0], "state_rate": f"{state[0][1]:,.0f}",
        "state_next": f"{state[1][0]} and {state[2][0]}", "credit": f"{credit[0]:.0%}",
    }  # fmt: skip


def for_website(con: duckdb.DuckDBPyConnection) -> dict[str, list[dict]]:
    """State and national figures the website shows, which its daily files do not hold."""

    def rows(sql: str) -> list[dict]:
        result = con.execute(sql)
        names = [column[0] for column in result.description]
        return [dict(zip(names, row, strict=True)) for row in result.fetchall()]

    return {
        "states": rows(
            f"""SELECT "State" AS name, "Code" AS code, "Column"::INT AS col, -"Row"::INT AS row,
                       round("Per 100,000", 3) AS rate, "Complaints" AS complaints,
                       round("Change" * 100, 1) AS change
                FROM "States" WHERE "Product" = '{NO_CREDIT}' ORDER BY "Place" """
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

MOVES = {
    "Worse than its count suggests": CORAL,
    "Better than its count suggests": BLUE,
    "About the same": PALE,
}
COLORS = {
    "Radar": {
        "Band": {"Top 5": "#f0636a", "6 to 10": "#6d9bf2", "Others": "#8793b5", "Ring": RING}
    },
    "Places": {"Move": MOVES},
    "Sizes": {"Move": MOVES},
    "Change": {"State": {"Now, higher": CORAL, "Now, lower": BLUE, "Year before": PALE}},
    "Months": {"Kind": {"Unusual jump": CORAL, "Usual": PALE}},
    "Answers": {"Level": {"High": BLUE, "Middle": PALE, "Low": CORAL}},
    "Kinds": {"Direction": {"Grew": CORAL, "Fell": BLUE}},
    "States": {
        "Band": {"Top 5": CORAL, "Others": BLUE},
        "Direction": {"Grew": CORAL, "Fell": BLUE},
    },
}
TABLES = (
    "Radar",
    "Places",
    "Sizes",
    "Change",
    "Trend",
    "Months",
    "Kinds",
    "Fixes",
    "Products",
    "Answers",
    "States",
    "Nation",
    "Records",
)
FORMATS = {
    "Complaints": "n#,##0", "Expected": "n#,##0", "Rate": "n#,##0.0", "Change": "p+0%;-0%",
    "Share": "p0%", "Relief": "p0%", "On time": "p0.0%", "Per 100,000": "n#,##0",
    "Against its average": "n0.0",
    "Fixed": "p0%",
    "Deposits": "n#,##0",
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


def run(
    text: str, size: float = 10, color: str = INK, font: str = "Tableau Book", bold=False
) -> str:
    weight = ' bold="true"' if bold else ""
    return (
        f'<run{weight} fontcolor="{color}" fontname="{font}" fontsize="{size}">{escape(text)}</run>'
    )


def plain(ref: str, size: float, font: str) -> str:
    """A value with no color of its own, so Tableau keeps it readable on dark and light."""
    return f'<run fontname="{font}" fontsize="{size}">{escape(f"<{ref}>")}</run>'


GAP = "\u2003"  # a wide space: Tableau drops ordinary ones between runs
BREAK = "<run>Æ\n</run>"


def text(*runs: str) -> str:
    return f"<formatted-text>{''.join(runs)}</formatted-text>"


def tooltip(title: str, *lines: tuple[str, str]) -> str:
    parts = [run(f"<{title}>", 12, font="Tableau Semibold")]
    for label, ref in lines:
        parts += [BREAK, run(f"{label} ", 10, MUTED), run(f"<{ref}>", 10, font="Tableau Semibold")]
    return f"<customized-tooltip>{text(*parts)}</customized-tooltip>"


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
    choice: tuple[str, Choice] | None = None  # column that must equal the parameter
    keep: tuple[str, list[str]] | None = None  # column and the values to keep
    at_most: tuple[str, int] | None = None
    sorts: list[tuple[str, str, str]] = field(default_factory=list)
    name_width: int = 0  # pixels kept for the names on the left
    background: str = SHEET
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
        if self.choice:
            column, parameter = self.choice
            calcs += (
                '<column caption="Chosen" datatype="boolean" name="[chosen]" role="dimension" '
                f'type="nominal"><calculation class="tableau" '
                f'formula="[{column}] = [Parameters].[{parameter.id}]" /></column>'
            )
            ref = f"[{t.source}].[none:chosen:nk]"
            refs.append(ref)
            filters += (
                f'<filter class="categorical" column="{ref}"><groupfilter function="member" '
                'level="[none:chosen:nk]" member="true" /></filter>'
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
        if self.choice:
            parameters = '<datasource name="Parameters" />'
            depends = (
                '<datasource-dependencies datasource="Parameters">'
                f"{self.choice[1].xml(with_members=False)}</datasource-dependencies>"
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
            f"{''.join(t.column_xml(c) for c in t.columns)}{calcs}"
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
        self.add(x, y, w, h, name=name, background=NAVY if name == "Radar" else SHEET)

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
        color, fill = (INK, GOLD) if current or filled else ("#ffffff", NAVY)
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

TABS = ["The radar", "Getting worse", "What goes wrong", "Where", "One company"]
BAND = 190  # height of the dark band on top
HALF = 564


def start_page(name: str, height: int, headline: str, lead: str) -> Page:
    """The same top on every page: name, page buttons, then the point the page makes."""
    page = Page(name, name, height, headline=headline, lead=lead)
    page.add(0, 0, WIDTH, BAND, "empty", background=NAVY)
    brand = run("Complaint Radar", 14, "#ffffff", "Tableau Semibold")
    page.words(28, 10, 220, 36, brand, background=NAVY)
    x = 1172
    for target in reversed(TABS):
        wide = 64 + 9 * len(target)
        x -= wide
        page.button(x, 12, wide, 32, target, target, target == name)
        x -= 6
    page.words(28, 68, 1120, 54, run(headline, 26, "#ffffff", "Tableau Bold"), background=NAVY)
    page.words(28, 122, 1000, 52, run(lead, 12, "#c3cce3"), background=NAVY)
    return page


def end_page(page: Page, note: str, following: str, label: str, period: str) -> None:
    page.note = note
    y = page.height - 88
    sources = (
        f" Sources: CFPB, FDIC, HMDA and Census Bureau, {period}. A complaint is one customer's "
        "account, not proof of wrongdoing."
    )
    page.words(28, y, 840, 68, run(note + sources, 9, MUTED))
    page.button(932, y + 10, 240, 42, label, following, False, filled=True)


def card(page, box, title, how, chart="", legend=(), head=64, beside=0) -> None:
    """One chart with its point on top and a line that explains how to read it."""
    x, y, w, h = box
    page.panel(x, y, w, h)
    words = [run(title, 13, font="Tableau Semibold"), BREAK]
    for i, (word, color) in enumerate(legend):
        words.append(run((GAP if i else "") + word, 10, color, "Tableau Semibold"))
    if legend:
        words.append(BREAK)
        head += 18
    words.append(run(how, 10, MUTED))
    page.words(x + 14, y + 8, w - 28 - beside, head, *words, background=SHEET)
    if chart:
        page.chart(chart, x + 14, y + head + 12, w - 28, h - head - 24)


def figure(page, x, y, w, value, meaning) -> None:
    page.panel(x, y, w, 92)
    page.words(
        x + 14,
        y + 6,
        w - 24,
        80,
        run(value, 21, font="Tableau Bold"),
        BREAK,
        run(meaning, 10, MUTED),
        background=SHEET,
    )


def bars(name, table, category, value, width, color="", by="", **more) -> Sheet:
    """Plain horizontal bars with the number at the end, longest first."""
    style = {"mark-labels-show": "true", "mark-labels-cull": "false", "size": "1.15"}
    if not color:
        style["mark-color"] = BLUE
    more.setdefault("axes", axis(table.num(value), "cols"))
    label = more.pop("label", table.num(value))
    tips = more.pop("tips", ())
    return Sheet(
        name=name,
        table=table,
        rows=table.dim(category),
        cols=table.num(value),
        panes=[
            Pane(
                "Bar",
                color=table.dim(color) if color else "",
                label=label,
                tips=tips,
                style=style,
                label_font={"font-size": "10"},
            )
        ],
        sorts=[(table.dim(category), table.num(by or value), "DESC")],
        name_width=width,
        **more,
    )


def line(name, table, x, y, color="", **more) -> Sheet:
    """A line over time with a value on each end."""
    style = {
        "size": "1.6",
        "mark-labels-show": "true",
        "mark-labels-mode": "line-ends",
        "mark-labels-line-first": "true",
        "mark-labels-line-last": "true",
    }
    if not color:
        style["mark-color"] = BLUE
    return Sheet(
        name=name,
        table=table,
        rows=table.num(y),
        cols=table.step(x),
        panes=[
            Pane(
                "Line",
                color=table.dim(color) if color else "",
                label=table.num(y),
                style=style,
                label_font={"font-size": "10"},
            )
        ],
        axes=axis(table.num(y), "rows", show=True) + axis(table.step(x), "cols", show=True),
        **more,
    )


def build(tables: dict[str, Table], f: dict[str, str], names: list[str], products: list[str]):
    view = Choice("View", "Place companies", FOR_SIZE, [BY_COUNT, FOR_SIZE])
    product = Choice(
        "Product", "Complaints about", NO_CREDIT, [NO_CREDIT, "All products", *products]
    )
    company = Choice("Company", "Company", f["top"], names)
    radar, places, change = tables["Radar"], tables["Places"], tables["Change"]
    months, goods, answers = tables["Months"], tables["Products"], tables["Answers"]
    states, records, sizes = tables["States"], tables["Records"], tables["Sizes"]
    trend, kinds, fixes, nation = (
        tables["Trend"],
        tables["Kinds"],
        tables["Fixes"],
        tables["Nation"],
    )
    label_on = {"mark-labels-show": "true", "mark-labels-cull": "false"}
    middle = {"text-align": "center", "vertical-align": "center"}
    code = plain(states.dim("Code"), 12, "Tableau Bold")
    rate = plain(states.num("Per 100,000"), 9, "Tableau Book")
    place = run(f"<{records.one('Place')}>", 18, font="Tableau Bold")
    detail = run(f"<{records.one('Detail')}>", 10, MUTED)
    fixed = run(f"<{answers.num('Relief')}>", 30, font="Tableau Bold")
    fixed_note = run("of closed complaints ended with money or another fix", 10, MUTED)

    sheets = [
        Sheet(
            name="Radar",
            table=radar,
            rows=f"({radar.num('Ring Y')} + {radar.num('Y')})",
            cols=radar.num("X"),
            panes=[
                Pane("Line", detail=(radar.dim("Company"),)),
                Pane(
                    "Line",
                    detail=(radar.dim("Company"),),
                    path=radar.step("Path"),
                    axis_name=radar.num("Ring Y"),
                    style={"mark-color": RING, "size": "0.35"},
                ),
                Pane(
                    "Circle",
                    color=radar.dim("Band"),
                    size=radar.num("Complaints"),
                    label=radar.dim("Company"),
                    detail=(radar.dim("Company"),),
                    tips=(
                        radar.num("Rate"),
                        radar.num("Place by count"),
                        radar.num("Place for size"),
                    ),
                    axis_name=radar.num("Y"),
                    style={"size": "2.4", **label_on},
                    cell={"text-align": "center", "vertical-align": "bottom"},
                    label_font={"font-size": "10", "color": "#ffffff"},
                    tooltip=tooltip(
                        radar.dim("Company"),
                        ("Complaints:", radar.num("Complaints")),
                        ("Per $1B in deposits:", radar.num("Rate")),
                        ("Place by count:", radar.num("Place by count")),
                        ("Place for its size:", radar.num("Place for size")),
                    ),
                ),
            ],
            axes=axis(radar.num("Ring Y"), "rows", -1.08, 1.08)
            + axis(radar.num("Y"), "rows", -1.08, 1.08, dual=True)
            + axis(radar.num("X"), "cols", -1.12, 1.12),
            choice=("View", view),
            background=NAVY,
        ),
        Sheet(
            name="Two lists",
            table=places,
            rows=places.num("Height"),
            cols=places.step("Across"),
            panes=[
                Pane(
                    "Line",
                    color=places.dim("Move"),
                    detail=(places.dim("Company"),),
                    label=places.one("Label"),
                    tips=(places.num("Complaints"), places.num("Rate")),
                    style={
                        "size": "1.1",
                        **label_on,
                        "mark-labels-mode": "line-ends",
                        "mark-labels-line-first": "true",
                        "mark-labels-line-last": "true",
                    },
                    label_font={"font-size": "9", "color": INK},
                    tooltip=tooltip(
                        places.dim("Company"),
                        ("Complaints:", places.num("Complaints")),
                        ("Per $1B in deposits:", places.num("Rate")),
                    ),
                )
            ],
            axes=axis(places.num("Height"), "rows", -23.7, -0.3)
            + axis(places.step("Across"), "cols", -0.62, 1.62),
        ),
        Sheet(
            name="Size and count",
            table=sizes,
            rows=sizes.num("Complaints"),
            cols=sizes.num("Deposits"),
            panes=[
                Pane(
                    "Circle",
                    color=sizes.dim("Move"),
                    label=sizes.dim("Company"),
                    tips=(sizes.num("Rate"),),
                    style={"size": "1.5", **label_on, "mark-labels-cull": "true"},
                    label_font={"font-size": "9", "color": INK},
                    tooltip=tooltip(
                        sizes.dim("Company"),
                        ("Complaints:", sizes.num("Complaints")),
                        ("Deposits, $ billions:", sizes.num("Deposits")),
                        ("Per $1B in deposits:", sizes.num("Rate")),
                    ),
                )
            ],
            axes=axis(sizes.num("Complaints"), "rows", 1000, 60000, log=True, show=True)
            + axis(sizes.num("Deposits"), "cols", 10, 9000, log=True, show=True),
        ),
        Sheet(
            name="All companies by month",
            table=trend,
            rows=trend.num("Complaints"),
            cols=trend.step("Month"),
            panes=[
                Pane(
                    "Area",
                    style={"mark-color": BLUE, "mark-transparency": "200"},
                    tooltip=tooltip(trend.step("Month"), ("Complaints:", trend.num("Complaints"))),
                )
            ],
            axes=axis(trend.num("Complaints"), "rows", show=True)
            + axis(trend.step("Month"), "cols", show=True),
            extra_style=f'<style-rule element="label"><format attr="text-format" '
            f'field="{trend.step("Month")}" value="*mmm yyyy" /></style-rule>',
        ),
        Sheet(
            name="Year on year",
            table=change,
            rows=f"({change.dim('Company')} / {change.dim('Change text')})",
            cols=f"({change.num('Rate line')} + {change.num('Rate')})",
            panes=[
                Pane("Line", detail=(change.dim("Company"),)),
                Pane(
                    "Line",
                    path=change.dim("Period"),
                    axis_name="x" + change.num("Rate line"),
                    style={"mark-color": PALE, "size": "1.3"},
                ),
                Pane(
                    "Circle",
                    color=change.dim("State"),
                    tips=(change.num("Change"), change.one("Period")),
                    axis_name="x" + change.num("Rate"),
                    style={"size": "1.5"},
                    tooltip=tooltip(
                        change.dim("Company"),
                        ("Period:", change.one("Period")),
                        ("Per $1B in deposits:", change.num("Rate")),
                    ),
                ),
            ],
            axes=axis(change.num("Rate line"), "cols", 4, 1000, log=True, show=True)
            + axis(change.num("Rate"), "cols", 4, 1000, log=True, dual=True),
            sorts=[(change.dim("Company"), change.num("Change"), "DESC")],
            name_width=150,
        ),
        Sheet(
            name="Month by month",
            table=months,
            rows=months.dim("Company"),
            cols=f"({months.part('Month', 'yr')} / {months.part('Month', 'mn')})",
            panes=[
                Pane(
                    "Square",
                    color=months.num("Against its average"),
                    label=months.one("Jump mark"),
                    tips=(months.num("Complaints"), months.num("Expected")),
                    style={**label_on, "size": "3"},
                    cell=middle,
                    label_font={"font-size": "8", "color": INK, "color-mode": "user"},
                    tooltip=tooltip(
                        months.dim("Company"),
                        ("Month:", months.part("Month", "mn")),
                        ("Year:", months.part("Month", "yr")),
                        ("Complaints:", months.num("Complaints")),
                        ("Expected:", months.num("Expected")),
                        ("Times its average:", months.num("Against its average")),
                    ),
                )
            ],
            marks=ramp(months.num("Against its average"), 0.2, 2.4, COOL_TO_WARM, center=1),
            sorts=[(months.dim("Company"), months.num("Company total"), "DESC")],
            name_width=150,
            extra_style=f'<style-rule element="label"><format attr="display" '
            f'field="{months.part("Month", "mn")}" value="false" /></style-rule>',
        ),
        bars(
            "Problems that grew",
            kinds,
            "Product",
            "Change",
            170,
            color="Direction",
            tips=(kinds.num("Complaints"), kinds.num("Complaints year before")),
        ),
        line("Fixes by year", fixes, "Year", "Fixed", keep=("Company", ["All companies"])),
        Sheet(
            name="What people report",
            table=goods,
            rows=goods.dim("Company"),
            cols=goods.dim("Product"),
            panes=[
                Pane(
                    "Square",
                    color=goods.num("Share"),
                    label=goods.num("Share"),
                    tips=(goods.num("Complaints"),),
                    style={**label_on, "size": "3"},
                    cell=middle,
                    label_font={"font-size": "9"},
                    tooltip=tooltip(
                        goods.dim("Company"),
                        ("Product:", goods.dim("Product")),
                        ("Share:", goods.num("Share")),
                        ("Complaints:", goods.num("Complaints")),
                    ),
                )
            ],
            marks=ramp(goods.num("Share"), 0, 0.9),
            sorts=[
                (goods.dim("Company"), goods.num("Company total"), "DESC"),
                (goods.dim("Product"), goods.num("Product total"), "DESC"),
            ],
            name_width=150,
        ),
        bars(
            "Who makes it right",
            answers,
            "Company",
            "Relief",
            136,
            color="Level",
            axes=axis(answers.num("Relief"), "cols", 0, 0.55),
            tips=(answers.num("On time"), answers.num("Complaints")),
        ),
        Sheet(
            name="State tiles",
            table=states,
            rows=states.num("Row"),
            cols=states.num("Column"),
            panes=[
                Pane(
                    "Square",
                    color=states.num("Per 100,000"),
                    label=states.dim("Code"),
                    more_labels=(states.num("Per 100,000"),),
                    detail=(states.dim("State"),),
                    label_style=f"<customized-label>{text(code, BREAK, rate)}</customized-label>",
                    tips=(states.num("Complaints"), states.num("Place")),
                    style={**label_on, "size": "6"},
                    cell=middle,
                    tooltip=tooltip(
                        states.dim("State"),
                        ("Per 100,000 people:", states.num("Per 100,000")),
                        ("Complaints:", states.num("Complaints")),
                        ("Place:", states.num("Place")),
                    ),
                )
            ],
            marks=ramp(states.num("Per 100,000")),
            axes=axis(states.num("Row"), "rows", -7.6, 0.6)
            + axis(states.num("Column"), "cols", -0.6, 11.6),
            choice=("Product", product),
        ),
        bars(
            "Highest states",
            states,
            "State",
            "Per 100,000",
            136,
            color="Band",
            choice=("Product", product),
            at_most=("Place", 15),
        ),
        bars(
            "States that grew",
            states,
            "State",
            "Change",
            136,
            color="Direction",
            choice=("Product", product),
            at_most=("Growth place", 12),
            tips=(states.num("Complaints"), states.num("Complaints year before")),
        ),
        bars(
            "Across the country",
            nation,
            "Product",
            "Per 100,000",
            200,
            tips=(nation.num("Complaints"), nation.num("Change")),
        ),
        Sheet(
            name="Its record",
            table=records,
            rows=records.dim("Measure"),
            cols="",
            panes=[
                Pane(
                    "Text",
                    label=records.one("Place"),
                    more_labels=(records.one("Detail"),),
                    label_style=f"<customized-label>{text(place, BREAK, detail)}</customized-label>",
                    style=label_on,
                    cell={"text-align": "left", "vertical-align": "center"},
                )
            ],
            choice=("Company", company),
            header_font=11,
            name_width=132,
            sorts=[(records.dim("Measure"), records.num("Order"), "ASC")],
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
            choice=("Company", company),
        ),
        bars("Its products", goods, "Product", "Complaints", 124, choice=("Company", company)),
        Sheet(
            name="Its answers",
            table=answers,
            rows="",
            cols="",
            panes=[
                Pane(
                    "Text",
                    label=answers.num("Relief"),
                    style=label_on,
                    label_style=f"<customized-label>{text(fixed, BREAK, fixed_note)}</customized-label>",
                    cell={"text-align": "left", "vertical-align": "top"},
                )
            ],
            choice=("Company", company),
        ),
        line("Its fixes by year", fixes, "Year", "Fixed", choice=("Company", company)),
    ]

    worse, better = (
        ("Worse than its count suggests", CORAL),
        ("Better than its count suggests", BLUE),
    )

    one = start_page(
        "The radar",
        1590,
        "The biggest pile is not the biggest problem",
        f"Big banks tend to collect more complaints: they have more customers. Count complaints and "
        f"{f['drop']} is {f['drop_count']}. Divide by deposits and it falls to {f['drop_size']}, while "
        f"{f['top']} climbs from {f['top_count']} to 1st.",
    )
    for i, (value, meaning) in enumerate(
        [
            (f["total"], f"complaints in 12 months about these {f['companies']} companies"),
            (f["median"], "complaints per $1 billion in deposits at the middle company"),
            (f["top_rate"], f"complaints per $1 billion at {f['top']}, the highest"),
            (f["fixed"], "of closed complaints ended with money or another fix"),
        ]
    ):
        figure(one, 28 + i * 290, 206, 274, value, meaning)
    card(
        one,
        (28, 314, 662, 742),
        "Closer to the center means a higher place",
        "Bigger dots have more complaints. Direction means nothing. Use the switch to see who moves.",
        legend=[("Top 5", CORAL), ("6 to 10", BLUE), ("Others", SLATE)],
        head=66,
        beside=186,
    )
    one.control(view, 500, 320, 176, 66, "list")
    one.chart("Radar", 42, 408, 634, 634)
    card(
        one,
        (706, 314, 466, 742),
        "The same companies, two lists",
        "Left: place by number of complaints. Right: place for its size. Steep lines changed most.",
        legend=[worse, better],
        head=78,
    )
    one.words(720, 420, 218, 26, run("By count", 10, MUTED, "Tableau Semibold"), background=SHEET)
    one.words(
        990, 420, 166, 26, run("For its size", 10, MUTED, "Tableau Semibold"), background=SHEET
    )
    one.chart("Two lists", 720, 446, 438, 598)
    card(
        one,
        (28, 1072, 1144, 418),
        f"Size explains only about {f['explained']} of the differences in count",
        "Bigger banks tend to get more complaints, so dots drift up to the right, but loosely. "
        "Up: complaints in 12 months. Across: deposits in $ billions. A dot far above others of its size is the one to question.",
        "Size and count",
        legend=[worse, better, ("About the same", SLATE)],
    )
    end_page(
        one,
        "Card lenders such as Bread Financial and Synchrony hold few deposits for their number of "
        "customers, which pushes them toward the center.",
        "Getting worse",
        "Next: getting worse",
        f["period"],
    )

    two = start_page(
        "Getting worse",
        1920,
        f"{f['rising']} of {f['companies']} drew more complaints for their size",
        f"Complaints grew faster than deposits almost everywhere. {f['fastest']} rose most, by "
        f"{f['fastest_change']}, though from a low start: {f['fastest_before']} to {f['fastest_now']} per "
        f"$1 billion. Only {f['falling']} fell.",
    )
    card(
        two,
        (28, 206, 1144, 330),
        f"Together, complaints are {f['times']} times what they were in early 2022",
        f"Complaints each month about all {f['answering']} companies, without credit reporting. The tallest "
        f"month is {f['spike']}, when {f['spiking']} companies had an unusual jump at once.",
        "All companies by month",
    )
    card(
        two,
        (28, 552, 1144, 620),
        "The rise is almost everywhere",
        "Each line runs from last year's rate to this year's, in complaints per $1 billion in deposits. "
        "The scale is stretched, so small and large rates both fit.",
        "Year on year",
        legend=[("Year before", SLATE), ("Now, higher", CORAL), ("Now, lower", BLUE)],
    )
    card(
        two,
        (28, 1188, 1144, 632),
        "When each company had its worst months",
        "Each square is one month compared with that company's own average. A dark dot marks an unusual jump: at "
        "least 1.5 times the expected number, and 50 more.",
        "Month by month",
        legend=[("Quieter than its average", BLUE), ("Busier than its average", CORAL)],
    )
    end_page(
        two,
        "Complaints to the CFPB are growing overall, so compare each company with the others before "
        "blaming it alone.",
        "What goes wrong",
        "Next: what goes wrong",
        f["period"],
    )

    three = start_page(
        "What goes wrong",
        1470,
        "Nearly all reply on time. Far fewer make it right.",
        f"{f['prompt']} of {f['answering']} companies answered at least 99% of complaints on time. What the "
        f"customer gets differs far more: {f['relief']} closed {f['relief_share']} with money or another fix, "
        "and several mortgage and loan servicers almost none.",
    )
    card(
        three,
        (28, 206, HALF, 350),
        f"{f['kind']} complaints grew fastest",
        "Change in complaints about these companies, against the 12 months before.",
        "Problems that grew",
        legend=[("Grew", CORAL), ("Fell", BLUE)],
    )
    card(
        three,
        (28 + HALF + 16, 206, HALF, 350),
        f"Fixes: {f['fixed_then']} in 2018, {f['fixed_now']} in 2026",
        "Share of closed complaints that ended with money or another fix, all companies together. "
        "2026 runs to October.",
        "Fixes by year",
    )
    card(
        three,
        (28, 572, 776, 800),
        "Card lenders, banks and mortgage firms draw different complaints",
        "Read across: the share of a company's complaints about each product. Darker is a larger share.",
        "What people report",
    )
    card(
        three,
        (820, 572, 352, 800),
        "Who makes it right",
        "Share of closed complaints that ended with money or another fix.",
        "Who makes it right",
    )
    end_page(
        three,
        "The CFPB records whether a reply was on time, not how many days it took. "
        f"{f['late']} was lowest, at {f['late_share']}. Rocket Mortgage includes Mr. Cooper.",
        "Where",
        "Next: where",
        f["period"],
    )

    four = start_page(
        "Where",
        1380,
        "The South speaks up most",
        f"{f['state']} files {f['state_rate']} complaints per 100,000 people, then {f['state_next']}. This "
        f"counts every company, and leaves out credit reporting at first because it is {f['credit']} of all "
        "complaints.",
    )
    card(
        four,
        (28, 206, 776, 660),
        "Complaints per 100,000 people",
        "Every state is drawn the same size, so small ones are not hidden. Darker is higher.",
        beside=246,
    )
    four.control(product, 560, 212, 228, 56, "compact")
    four.chart("State tiles", 42, 290, 748, 562)
    card(
        four,
        (820, 206, 352, 660),
        "The 15 highest",
        "Complaints per 100,000 people.",
        "Highest states",
        legend=[("Top 5", CORAL)],
    )
    card(
        four,
        (28, 882, HALF, 400),
        "Where complaints grew fastest",
        "Change against the 12 months before, for the product chosen above. States with fewer than 100 "
        "complaints a year ago are left out.",
        "States that grew",
        head=78,
    )
    card(
        four,
        (28 + HALF + 16, 882, HALF, 400),
        "What the whole country complains about",
        "Complaints per 100,000 people, every company. Credit reporting is left out: it would be "
        f"{f['credit_rate']}, far off this scale.",
        "Across the country",
        head=78,
    )
    end_page(
        four,
        "A high rate can mean more problems, or more people who know where to complain.",
        "One company",
        "Next: one company",
        f["period"],
    )

    five = start_page(
        "One company",
        1310,
        "Now look up yours",
        "Choose a company to see its place on each measure, its busiest months, what people complain about "
        "and how often they get something back.",
    )
    five.panel(28, 206, 440, 360)
    five.control(company, 42, 216, 408, 56, "compact")
    five.chart("Its record", 42, 284, 412, 268)
    card(
        five,
        (484, 206, 688, 360),
        "Its complaints each month",
        "Without credit reporting. A jump is at least 1.5 times the expected number, and 50 more.",
        "Its months",
        legend=[("Unusual jump", CORAL)],
    )
    card(
        five,
        (28, 582, 440, 206),
        "What the customer gets",
        f"In the latest 12 months. The middle company gives a fix to about {f['fix_median']}.",
        "Its answers",
    )
    card(
        five,
        (484, 582, 688, 630),
        "What its complaints are about",
        "Number of complaints in the latest 12 months. The longest bar is its biggest source of trouble.",
        "Its products",
    )
    card(
        five,
        (28, 804, 440, 408),
        "Is it fixing more, or less?",
        "Share of closed complaints that ended with money or another fix, by year.",
        "Its fixes by year",
    )
    end_page(
        five,
        "Places run from most complaints for its size to fewest. Merged companies count as one. Ask "
        "your own question at complaint-radar-site.onrender.com.",
        "The radar",
        "Back to the radar",
        f["period"],
    )
    return [view, product, company], sheets, [one, two, three, four, five]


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
        f'role="measure" type="quantitative" />{instances}'
        '<layout dim-ordering="alphabetic" measure-ordering="alphabetic" show-structure="true" />'
        f"{color_rules}"
        f'<object-graph><objects><object caption="Extract" id="{obj}"><properties context="">{relation}'
        "</properties></object></objects></object-graph></datasource>"
    )


# Without these, Tableau's own window leaves the charts of hidden sheets blank.
CARDS = (
    '<cards><edge name="left"><strip size="160"><card type="pages" /><card type="filters" />'
    '<card type="marks" /></strip></edge><edge name="top"><strip size="2147483647">'
    '<card type="columns" /></strip><strip size="2147483647"><card type="rows" /></strip>'
    '<strip size="31"><card type="title" /></strip></edge></cards>'
)


def workbook_xml(tables, types, choices, sheets, pages) -> str:
    sheet_windows = "".join(
        f'<window class="worksheet" hidden="true" name={quoteattr(s.name)}>{CARDS}<simple-id uuid="{guid("window " + s.name)}" />'
        "</window>"
        for s in sheets
    )
    return (
        "<?xml version='1.0' encoding='utf-8' ?>\n"
        '<workbook original-version="18.1" source-build="2026.3.2 (20263.26.1120.1648)" '
        'source-platform="mac" version="18.1"><document-format-change-manifest>'
        "<AnimationOnByDefault /><BasicButtonObject /><BasicButtonObjectTextSupport /><MarkAnimation /><ObjectModelEncapsulateLegacy /><ObjectModelTableType />"
        "<SchemaViewerObjectModel /><SheetIdentifierTracking /><SortTagCleanup />"
        "<WindowsPersistSimpleIdentifiers /></document-format-change-manifest><datasources>"
        '<datasource hasconnection="false" inline="true" name="Parameters" version="18.1">'
        f'<aliases enabled="yes" />{"".join(c.xml() for c in choices)}</datasource>'
        f"{''.join(datasource_xml(t, types[t.name]) for t in tables.values())}</datasources>"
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
            tables[name] = Table(name, {c: k[0] for c, k in kinds.items()}, COLORS.get(name, {}))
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
        names = [
            r[0]
            for r in con.execute('SELECT DISTINCT "Company" FROM "Records" ORDER BY 1').fetchall()
        ]
        products = [
            r[0]
            for r in con.execute(
                f"""SELECT DISTINCT "Product" FROM "States"
                    WHERE "Product" NOT IN ('{NO_CREDIT}', 'All products') ORDER BY 1"""
            ).fetchall()
        ]
        choices, sheets, pages = build(tables, facts, names, products)
        website = for_website(con)
        with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr(
                "Complaint Radar.twb", workbook_xml(tables, types, choices, sheets, pages)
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
    FOR_WEBSITE.write_text(
        json.dumps({"period": facts["period"], "pages": described_pages, **website}, indent=1)
        + "\n"
    )
    print(f"{OUTPUT.name}: {len(pages)} pages, {len(sheets)} charts")
    for key, value in facts.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
