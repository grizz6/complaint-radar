# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=1.4", "tableauhyperapi>=0.0.27579"]
# ///
# ruff: noqa: E501 (the workbook is XML, and breaking its lines makes it harder to read)
"""Build the three-page Tableau dashboard: its data files and the workbook itself.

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

ALL = "all_per_billion_deposits"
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

    # Distance from the center grows with the square root of the rank, so dots spread evenly.
    # Rings share the table with the dots; 99 keeps each out of the other's axis.
    con.execute("""
        CREATE TABLE "Radar" AS
        SELECT company AS "Company", 0 AS "Path",
               sqrt((size_rank - 0.5) / companies) * cos(radians(degrees)) AS "X",
               sqrt((size_rank - 0.5) / companies) * sin(radians(degrees)) AS "Y",
               99.0 AS "Line Y", complaints AS "Complaints", rate AS "Rate",
               count_rank AS "Place by count", size_rank AS "Place for size",
               CASE WHEN size_rank <= 5 THEN 'Top 5' WHEN size_rank <= 10 THEN '6 to 10'
                    ELSE 'Others' END AS "Band"
        FROM ranked JOIN bearings USING (company)
        UNION ALL
        SELECT 'Ring ' || ring, step, sqrt(ring / companies) * cos(radians(step * 3)), 99.0,
               sqrt(ring / companies) * sin(radians(step * 3)), 1, NULL, NULL, NULL, 'Line'
        FROM (SELECT DISTINCT companies FROM ranked), (VALUES (5), (10), (15), (23)) AS r(ring),
             range(0, 121) AS s(step)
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
        SELECT a.company AS "Company",
               CASE WHEN r.company IS NULL THEN 'Not ranked for its size'
                    ELSE format('#{{}} of {{}} for its size, #{{}} by count', size_rank, companies, count_rank)
               END AS "Place",
               CASE WHEN r.company IS NULL THEN 'It holds no deposits that fit its complaints.'
                    ELSE format('{{:.1f}} complaints per $1 billion in deposits, {{}} {{:.0f}}% in a year.',
                                rate, CASE WHEN r.change >= 0 THEN 'up' ELSE 'down' END, round(abs(r.change) * 100))
               END AS "Rate",
               format('{{:.0f}}% ended with money or another fix. The middle bank: {{:.0f}}%.',
                      round(a.relief_pct), round(m.fixed * 100)) AS "Fixes"
        FROM {mart("company_responses")} AS a LEFT JOIN ranked AS r USING (company), middle AS m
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
    con.execute(f"""
        CREATE TABLE "States" AS
        WITH source AS (
            SELECT state_name, state_code, population, product_category AS product, complaints AS n,
                   prior_complaints AS prior
            FROM {mart("state_rates")}
        ), choices AS (
            SELECT * FROM source WHERE product <> 'Credit reporting'
            UNION ALL SELECT state_name, state_code, any_value(population), '{NO_CREDIT}', sum(n),
                             sum(prior)
                      FROM source WHERE product <> 'Credit reporting' GROUP BY ALL
        )
        SELECT state_name AS "State", state_code AS "Code", product AS "Product",
               n::BIGINT AS "Complaints", n / population * 100000 AS "Per 100,000",
               n / nullif(prior, 0) - 1 AS "Change", col::DOUBLE AS "Column",
               -row_number::DOUBLE AS "Row",
               row_number() OVER (PARTITION BY product ORDER BY n / population DESC) AS "Place"
        FROM choices JOIN tiles ON code = state_code
    """)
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
               fixed AS "Fixed",
               format('{{:.0f}}, {{}}', listed.n / people.n * 100000,
                      CASE WHEN abs(listed.n / prior - 1) < 0.005 THEN 'no change'
                           ELSE format('{{}} {{:.0f}}%', CASE WHEN listed.n >= prior THEN 'up' ELSE 'down' END,
                                       round(abs(listed.n / prior - 1) * 100)) END) AS "Label"
        FROM listed LEFT JOIN fixes ON product = product_category, people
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
        f"""SELECT "State", "Per 100,000" FROM "States" WHERE "Product" = '{NO_CREDIT}'
            ORDER BY "Place" LIMIT 3"""
    ).fetchall()
    lowest = one(
        f"""SELECT "State", "Per 100,000" FROM "States"
            WHERE "Product" = '{NO_CREDIT}' AND "State" <> 'Puerto Rico' ORDER BY "Place" DESC"""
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

DOTS = {"Chosen": GOLD, "Line": RING}
COLORS = {
    "Radar": {"Look": {"Top 5": "#ee656c", "6 to 10": "#6d9bf2", "Others": "#7483aa", **DOTS}},
    "Field": {"Look": {"Worse on both": CORAL, "Others": PALE, **DOTS}},
    "Months": {"Kind": {"Unusual jump": CORAL, "Usual": PALE}},
    "Problems": {"Band": {"Rarely fixed": CORAL, "Others": BLUE}},
    "Nation": {"Look": {"Chosen": GOLD, "Others": BLUE}},
}
# Columns Tableau works out itself, because they depend on what the reader clicked.
CLICKED = {
    "Radar": {"Look": "IF [Company] = [Parameters].[Company] THEN 'Chosen' ELSE [Band] END"},
    "Field": {
        "Look": "IF [Company] = [Parameters].[Company] THEN 'Chosen' ELSE [Band] END",
        "Name": "IF [Company] = [Parameters].[Company] OR [Band] = 'Worse on both' "
        "THEN [Company] ELSE '' END",
    },
    "Nation": {"Look": "IF [Product] = [Parameters].[Product] THEN 'Chosen' ELSE 'Others' END"},
}
TABLES = ("Radar", "Field", "Chosen", "Months", "Problems", "States", "Nation")
FORMATS = {
    "Complaints": "n#,##0", "Expected": "n#,##0", "Rate": "n#,##0.0", "Per 100,000": "n#,##0",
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


def choices(bank: str, names: list[str], products: list[str]) -> list[Choice]:
    return [
        Choice("Company", "Company", bank, names),
        Choice("Product", "Product", NO_CREDIT, [NO_CREDIT, *products]),
    ]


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
        if self.choice or self.listens:
            parameters = '<datasource name="Parameters" />'
            used = (
                [self.choice[1]]
                if self.choice
                else [
                    c
                    for c in choices("", [], [])
                    if any(f"[{c.id}]" in x for x in t.clicked.values())
                ]
            )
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

TABS = ["The radar", "Who fixes it", "What and where"]
BAND = 150  # height of the dark band on top


def start_page(name: str, height: int, headline: str, lead: str) -> Page:
    """The same top on every page: name, page buttons, then the point the page makes."""
    page = Page(name, name, height, headline=headline, lead=lead)
    page.add(0, 0, WIDTH, BAND, "empty", background=NAVY)
    brand = run("Complaint Radar", 13, "#ffffff", "Tableau Semibold")
    page.words(28, 10, 220, 36, brand, background=NAVY)
    x = 1172
    for target in reversed(TABS):
        wide = 64 + 9 * len(target)
        x -= wide
        page.button(x, 12, wide, 32, target, target, target == name)
        x -= 6
    page.words(28, 58, 1140, 46, run(headline, 22, "#ffffff", "Tableau Semibold"), background=NAVY)
    page.words(28, 102, 1140, 34, run(lead, 11, "#c9d1e6"), background=NAVY)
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


def card(page, box, title, how, chart, head=58, gap=0) -> None:
    """One chart with a title and a line that says how to use it."""
    x, y, w, h = box
    page.panel(x, y, w, h)
    words = [run(title, 13, font="Tableau Semibold"), BREAK, run(how, 10, MUTED)]
    page.words(x + 16, y + 10, w - 32, head, *words, background=SHEET)
    # The gap leaves room for a control between the words and the chart.
    page.chart(chart, x + 16, y + head + gap + 14, w - 32, h - head - gap - 28)


def dots(name, table, color, label, limits, sizes, background, ink, tip, crowded=False) -> Sheet:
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
    )


def build(tables: dict[str, Table], f: dict[str, str], names: list[str], products: list[str]):
    company, product = choices(f["worst"], names, products)
    radar, field_, chosen = tables["Radar"], tables["Field"], tables["Chosen"]
    months, problems, states, nation = (
        tables["Months"],
        tables["Problems"],
        tables["States"],
        tables["Nation"],
    )
    shown = {"mark-labels-show": "true", "mark-labels-cull": "false"}
    middle = {"text-align": "center", "vertical-align": "center"}
    code = plain(states.dim("Code"), 12, "Tableau Bold")
    rate = plain(states.num("Per 100,000"), 9, "Tableau Book")
    record = text(
        run(f"<{chosen.dim('Company')}>", 20, font="Tableau Semibold"),
        BREAK,
        run(f"<{chosen.one('Place')}>", 12, font="Tableau Semibold"),
        BREAK,
        run(f"<{chosen.one('Rate')}>", 11, MUTED),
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
            NAVY,
            "#ffffff",
            [
                ("Per $1B in deposits:", radar.num("Rate")),
                ("Place by count:", radar.num("Place by count")),
                ("Place for its size:", radar.num("Place for size")),
            ],
        ),
        Sheet(
            name="Its record",
            table=chosen,
            rows="",
            cols="",
            panes=[
                Pane(
                    "Text",
                    label=chosen.dim("Company"),
                    more_labels=(chosen.one("Place"), chosen.one("Rate"), chosen.one("Fixes")),
                    label_style=f"<customized-label>{record}</customized-label>",
                    style=shown,
                    cell={"text-align": "left", "vertical-align": "top"},
                )
            ],
            choice=("Company", company),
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
        dots(
            "Worse and fixes less",
            field_,
            PALE,
            field_.one("Name"),
            ((-0.14, 0.86), (-0.02, 0.5)),
            "2.2",
            SHEET,
            INK,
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
                    color=problems.dim("Band"),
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
            choice=("Company", company),
            at_most=("Place", 6),
            name_width=150,
            sorts=[(problems.dim("Product"), problems.num("Complaints"), "DESC")],
        ),
        Sheet(
            name="Across the country",
            table=nation,
            rows=nation.dim("Product"),
            cols=nation.num("Per 100,000"),
            panes=[
                Pane(
                    "Bar",
                    color=nation.dim("Look"),
                    label=nation.one("Label"),
                    tips=(nation.num("Complaints"),),
                    style={**shown, "size": "1.1"},
                    label_font={"font-size": "10"},
                    tooltip=tooltip(
                        nation.dim("Product"),
                        ("Complaints:", nation.num("Complaints")),
                        ("Per 100,000 people:", nation.num("Per 100,000")),
                    ),
                )
            ],
            axes=axis(nation.num("Per 100,000"), "cols", 0, 330),
            listens=True,
            name_width=196,
            sorts=[(nation.dim("Product"), nation.num("Complaints"), "DESC")],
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
                    tips=(states.num("Change"), states.num("Place")),
                    style={**shown, "size": "5.4"},
                    cell=middle,
                    tooltip=tooltip(
                        states.dim("State"),
                        ("Per 100,000 people:", states.num("Per 100,000")),
                        ("Change in a year:", states.num("Change")),
                        ("Place:", states.num("Place")),
                    ),
                )
            ],
            marks=ramp(states.num("Per 100,000")),
            axes=axis(states.num("Row"), "rows", -7.6, 0.6)
            + axis(states.num("Column"), "cols", -0.6, 11.6),
            choice=("Product", product),
        ),
    ]

    left, right, top = (28, 660), (704, 468), BAND + 18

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
        "The closer to the center, the more complaints per $1 billion in deposits. Click a bank.",
        "Radar",
    )
    one.panel(right[0], top, right[1], 158)
    one.chart("Its record", right[0] + 16, top + 14, right[1] - 32, 136)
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
        "which pulls them toward the center.",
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
        "Further right is getting worse. Lower down is fixing less.",
        "The lines are the middle bank. Coral is worse on both. Click a bank.",
        "Worse and fixes less",
    )
    card(
        two,
        (right[0], top, right[1], 684),
        "Why: what the chosen bank's customers report",
        f"Some problems are rarely fixed anywhere: {f['mortgage_fixed']} of mortgage complaints, against "
        f"{f['card_fixed']} for credit cards. Coral is under 10%.",
        "Its problems",
        head=78,
        gap=56,
    )
    two.control(company, right[0] + 16, top + 92, 260, 46, "compact")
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
        f"{f['state_rate']} per 100,000 people, against {f['state_low_rate']}. {f['state_next']} come next. "
        "Choose a problem to see where it is reported most.",
    )
    card(
        three,
        (28, top, 452, 584),
        "What people complain about",
        "Complaints per 100,000 people, and the change in a year. Click one.",
        "Across the country",
    )
    card(
        three,
        (496, top, 676, 584),
        "Where",
        "Every state is drawn the same size. Darker is more complaints per 100,000 people.",
        "State tiles",
    )
    end_page(
        three,
        "Counts every company, not only the large banks. Credit reporting is left out, because it "
        "is far larger than everything else together.",
        "The radar",
        "Back to the radar",
        f["period"],
    )
    links = [
        Link("The radar", "Radar", radar.dim("Company"), company),
        Link("Who fixes it", "Worse and fixes less", field_.dim("Company"), company),
        Link("What and where", "Across the country", nation.dim("Product"), product),
    ]
    return [company, product], sheets, [one, two, three], links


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
    used = [c for c in choices("", [], []) if any(f"[{c.id}]" in x for x in table.clicked.values())]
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
        names = [r[0] for r in con.execute('SELECT "Company" FROM "Chosen" ORDER BY 1').fetchall()]
        products = [
            r[0]
            for r in con.execute(
                f"""SELECT DISTINCT "Product" FROM "States"
                    WHERE "Product" <> '{NO_CREDIT}' ORDER BY 1"""
            ).fetchall()
        ]
        parameters, sheets, pages, links = build(tables, facts, names, products)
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
    FOR_WEBSITE.write_text(
        json.dumps({"period": facts["period"], "pages": described_pages, **website}, indent=1)
        + "\n"
    )
    print(f"{OUTPUT.name}: {len(pages)} pages, {len(sheets)} charts")
    for key, value in facts.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
