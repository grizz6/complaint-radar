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

# The look of a printed radar plotting sheet. The website uses the same colors.
INK, MUTED, PAPER, SHEET = "#12302b", "#4f6860", "#eef5f1", "#ffffff"
RING, GREEN, PALE, HAZARD, CANARY = "#b4d3c7", "#2c7a66", "#9dbfb3", "#c2185b", "#ffe067"
RAMP = ["#e6f1ec", "#a9cfc1", "#5fa08d", "#2c7a66", "#12302b"]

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
            SELECT state_name, state_code, population, product_category AS product, complaints AS n
            FROM {mart("state_rates")}
        ), choices AS (
            SELECT * FROM source
            UNION ALL SELECT state_name, state_code, any_value(population), '{NO_CREDIT}', sum(n)
                      FROM source WHERE product <> 'Credit reporting' GROUP BY ALL
            UNION ALL SELECT state_name, state_code, any_value(population), 'All products', sum(n)
                      FROM source GROUP BY ALL
        )
        SELECT state_name AS "State", state_code AS "Code", product AS "Product",
               n::BIGINT AS "Complaints", n / population * 100000 AS "Per 100,000",
               col::DOUBLE AS "Column", -row_number::DOUBLE AS "Row",
               row_number() OVER (PARTITION BY product ORDER BY n / population DESC) AS "Place"
        FROM choices JOIN tiles ON code = state_code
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
    return {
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


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


# ---------------------------------------------------------------- workbook pieces

COLORS = {
    "Radar": {"Band": {"Top 5": HAZARD, "6 to 10": GREEN, "Others": PALE, "Ring": RING}},
    "Places": {"Move": {"Worse than its count suggests": HAZARD,
                        "Better than its count suggests": GREEN, "About the same": "#c9d8d2"}},
    "Change": {"State": {"Now, higher": HAZARD, "Now, lower": GREEN, "Year before": PALE}},
    "Months": {"Kind": {"Unusual jump": HAZARD, "Usual": PALE}},
    "Answers": {"Level": {"High": GREEN, "Middle": PALE, "Low": HAZARD}},
}  # fmt: skip
TABLES = ("Radar", "Places", "Change", "Months", "Products", "Answers", "States", "Records")
FORMATS = {
    "Complaints": "n#,##0", "Expected": "n#,##0", "Rate": "n#,##0.0", "Change": "p+0%;-0%",
    "Share": "p0%", "Relief": "p0%", "On time": "p0.0%", "Per 100,000": "n#,##0",
    "Against its average": "n0.0",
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


def ramp(ref: str, low: float, high: float, colors: list[str] = RAMP) -> str:
    steps = "".join(f"<color>{c}</color>" for c in colors)
    return (
        f'<encoding attr="color" field="{ref}" max="{high}" min="{low}" type="custom-interpolated">'
        f'<color-palette custom="true" name="" type="ordered-sequential">{steps}</color-palette>'
        "</encoding>"
    )


def axis(ref: str, scope: str, low=None, high=None, log=False, dual=False, show=False) -> str:
    out = f'<format attr="title" class="0" field="{ref}" scope="{scope}" value="" />'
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
            calcs += (
                '<column caption="Shown" datatype="boolean" name="[shown]" role="dimension" '
                f'type="nominal"><calculation class="tableau" formula="[{column}] &lt;= {top}" />'
                "</column>"
            )
            ref = f"[{t.source}].[none:shown:nk]"
            refs.append(ref)
            filters += (
                f'<filter class="categorical" column="{ref}"><groupfilter function="member" '
                'level="[none:shown:nk]" member="true" /></filter>'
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
            f'<style-rule element="pane"><format attr="band-color" scope="rows" value="{SHEET}" />'
            f'</style-rule><style-rule element="header">{widths}'
            f'<format attr="band-color" scope="rows" value="{SHEET}" />'
            f'<format attr="font-size" value="{self.header_font}" />'
            f'<format attr="color" value="{INK}" /></style-rule>'
            f'<style-rule element="label"><format attr="font-size" value="{self.header_font}" />'
            f'<format attr="color" value="{INK}" /></style-rule>'
            '<style-rule element="field-labels-decoration"><format attr="display" value="false" />'
            f'</style-rule><style-rule element="mark">{self.marks}</style-rule>'
            '<style-rule element="worksheet"><format attr="display-field-labels" scope="rows" '
            'value="false" /><format attr="display-field-labels" scope="cols" value="false" />'
            f'</style-rule><style-rule element="table"><format attr="background-color" '
            f'value="{SHEET}" /></style-rule>{off}{self.extra_style}</style>'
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
        self.add(x, y, w, h, name=name, background=SHEET)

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

    def button(self, x, y, w, h, label: str, target: str, current: bool) -> None:
        color, fill = (INK, CANARY) if current else ("#ffffff", INK)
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

TABS = [
    ("The radar", "The radar"),
    ("Getting worse", "Getting worse"),
    ("What goes wrong", "What goes wrong"),
    ("Where", "Where"),
    ("One company", "One company"),
]


def start_page(name: str, height: int, headline: str, lead: str) -> Page:
    """The same top on every page: name, page buttons, then the point the page makes."""
    page = Page(name, name, height, headline=headline, lead=lead)
    page.add(0, 0, WIDTH, 52, "empty", background=INK)
    page.words(
        28, 8, 220, 36, run("Complaint Radar", 14, "#ffffff", "Tableau Semibold"), background=INK
    )
    for i, (target, label) in enumerate(TABS):
        page.button(440 + i * 148, 10, 140, 32, label, target, target == name)
    page.words(28, 76, 1060, 58, run(headline, 27, font="Tableau Bold"))
    page.words(28, 136, 900, 52, run(lead, 12, MUTED))
    return page


def end_page(page: Page, note: str, following: str, label: str, period: str) -> None:
    y = page.height - 92
    page.words(
        28,
        y,
        820,
        72,
        run(note + " ", 9, MUTED),
        run(
            f"Sources: CFPB, FDIC, HMDA and Census Bureau, {period}. A complaint is one customer's "
            "account, not proof of wrongdoing.",
            9,
            MUTED,
        ),
    )
    page.button(932, y + 12, 240, 42, label, following, False)


def build(tables: dict[str, Table], f: dict[str, str], names: list[str], products: list[str]):
    view = Choice("View", "Place companies", FOR_SIZE, [BY_COUNT, FOR_SIZE])
    product = Choice(
        "Product", "Complaints about", NO_CREDIT, [NO_CREDIT, "All products", *products]
    )
    company = Choice("Company", "Company", f["top"], names)
    radar, places, change = tables["Radar"], tables["Places"], tables["Change"]
    months, goods, answers = tables["Months"], tables["Products"], tables["Answers"]
    states, records = tables["States"], tables["Records"]
    label_on = {"mark-labels-show": "true", "mark-labels-cull": "false"}
    sheets: list[Sheet] = []
    code = plain(states.dim("Code"), 12, "Tableau Bold")
    rate = plain(states.num("Per 100,000"), 9, "Tableau Book")

    sheets.append(
        Sheet(
            "Radar",
            radar,
            f"({radar.num('Ring Y')} + {radar.num('Y')})",
            radar.num("X"),
            [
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
                    style={"size": "2.4", **label_on, "mark-transparency": "235"},
                    cell={"text-align": "center", "vertical-align": "bottom"},
                    label_font={"font-size": "10", "color": INK},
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
        )
    )
    sheets.append(
        Sheet(
            "Two lists",
            places,
            places.num("Height"),
            places.step("Across"),
            [
                Pane(
                    "Line",
                    color=places.dim("Move"),
                    detail=(places.dim("Company"),),
                    label=places.one("Label"),
                    tips=(places.num("Complaints"), places.num("Rate")),
                    style={
                        "size": "1.1",
                        "mark-labels-show": "true",
                        "mark-labels-cull": "false",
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
        )
    )
    sheets.append(
        Sheet(
            name_width=150,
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
        )
    )
    sheets.append(
        Sheet(
            name_width=150,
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
                    cell={"text-align": "center", "vertical-align": "center"},
                    label_font={"font-size": "8", "color": CANARY, "color-mode": "user"},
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
            marks=ramp(months.num("Against its average"), 0.3, 2.2),
            sorts=[(months.dim("Company"), months.num("Company total"), "DESC")],
            extra_style=f'<style-rule element="header"><format attr="height" field="{months.part("Month", "mn")}" value="1" /></style-rule>'
            f'<style-rule element="label"><format attr="display" field="{months.part("Month", "mn")}" value="false" /></style-rule>',
        )
    )
    sheets.append(
        Sheet(
            name_width=150,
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
                    cell={"text-align": "center", "vertical-align": "center"},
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
        )
    )
    sheets.append(
        Sheet(
            name_width=136,
            name="Who makes it right",
            table=answers,
            rows=answers.dim("Company"),
            cols=answers.num("Relief"),
            panes=[
                Pane(
                    "Bar",
                    color=answers.dim("Level"),
                    label=answers.num("Relief"),
                    tips=(answers.num("On time"), answers.num("Complaints")),
                    style={**label_on, "size": "1.1"},
                    label_font={"font-size": "10"},
                    tooltip=tooltip(
                        answers.dim("Company"),
                        ("Closed with money or a fix:", answers.num("Relief")),
                        ("Answered on time:", answers.num("On time")),
                    ),
                )
            ],
            axes=axis(answers.num("Relief"), "cols", 0, 0.52),
            sorts=[(answers.dim("Company"), answers.num("Relief"), "DESC")],
        )
    )
    sheets.append(
        Sheet(
            "State tiles",
            states,
            states.num("Row"),
            states.num("Column"),
            [
                Pane(
                    "Square",
                    color=states.num("Per 100,000"),
                    label=states.dim("Code"),
                    detail=(states.dim("State"),),
                    tips=(states.num("Complaints"), states.num("Place")),
                    style={**label_on, "size": "6"},
                    cell={"text-align": "center", "vertical-align": "center"},
                    more_labels=(states.num("Per 100,000"),),
                    label_style=f"<customized-label>{text(code, BREAK, rate)}</customized-label>",
                    tooltip=tooltip(
                        states.dim("State"),
                        ("Per 100,000 people:", states.num("Per 100,000")),
                        ("Complaints:", states.num("Complaints")),
                        ("Place:", states.num("Place")),
                    ),
                )
            ],
            marks=f'<encoding attr="color" field="{states.num("Per 100,000")}" type="custom-interpolated">'
            '<color-palette custom="true" name="" type="ordered-sequential">'
            + "".join(f"<color>{c}</color>" for c in RAMP)
            + "</color-palette></encoding>",
            axes=axis(states.num("Row"), "rows", -7.6, 0.6)
            + axis(states.num("Column"), "cols", -0.6, 11.6),
            choice=("Product", product),
        )
    )
    sheets.append(
        Sheet(
            name_width=136,
            name="Highest states",
            table=states,
            rows=states.dim("State"),
            cols=states.num("Per 100,000"),
            panes=[
                Pane(
                    "Bar",
                    label=states.num("Per 100,000"),
                    style={**label_on, "mark-color": GREEN, "size": "1.1"},
                    label_font={"font-size": "10"},
                )
            ],
            axes=axis(states.num("Per 100,000"), "cols"),
            choice=("Product", product),
            at_most=("Place", 15),
            sorts=[(states.dim("State"), states.num("Per 100,000"), "DESC")],
        )
    )
    sheets.append(
        Sheet(
            name_width=132,
            name="Its record",
            table=records,
            rows=records.dim("Measure"),
            cols="",
            panes=[
                Pane(
                    "Text",
                    label=records.one("Place"),
                    more_labels=(records.one("Detail"),),
                    style=label_on,
                    label_style=f"<customized-label>{text(run(f'<{records.one("Place")}>', 18, font='Tableau Bold'), BREAK, run(f'<{records.one("Detail")}>', 10, MUTED))}</customized-label>",
                    cell={"text-align": "left", "vertical-align": "center"},
                )
            ],
            choice=("Company", company),
            header_font=11,
            sorts=[(records.dim("Measure"), records.num("Order"), "ASC")],
        )
    )
    sheets.append(
        Sheet(
            "Its months",
            months,
            months.num("Complaints"),
            f"[{months.source}].[none:Month:qk]",
            [
                Pane(
                    "Bar",
                    color=months.dim("Kind"),
                    tips=(months.num("Expected"),),
                    style={"size": "0.9"},
                    tooltip=tooltip(
                        f"[{months.source}].[none:Month:qk]",
                        ("Complaints:", months.num("Complaints")),
                        ("Expected:", months.num("Expected")),
                    ),
                )
            ],
            axes=axis(months.num("Complaints"), "rows", show=True)
            + axis(f"[{months.source}].[none:Month:qk]", "cols", show=True),
            choice=("Company", company),
        )
    )
    sheets.append(
        Sheet(
            name_width=124,
            name="Its products",
            table=goods,
            rows=goods.dim("Product"),
            cols=goods.num("Complaints"),
            panes=[
                Pane(
                    "Bar",
                    label=goods.num("Complaints"),
                    style={**label_on, "mark-color": GREEN, "size": "1.1"},
                    label_font={"font-size": "10"},
                )
            ],
            axes=axis(goods.num("Complaints"), "cols"),
            choice=("Company", company),
            sorts=[(goods.dim("Product"), goods.num("Complaints"), "DESC")],
        )
    )
    sheets.append(
        Sheet(
            "Its answers",
            answers,
            "",
            "",
            [
                Pane(
                    "Text",
                    label=answers.num("Relief"),
                    style=label_on,
                    tips=(answers.num("On time"),),
                    label_style=f"<customized-label>{text(run(f'<{answers.num("Relief")}>', 30, font='Tableau Bold'), BREAK, run('of closed complaints ended with money or another fix', 10, MUTED))}</customized-label>",
                    cell={"text-align": "left", "vertical-align": "top"},
                )
            ],
            choice=("Company", company),
        )
    )

    # Page 1
    one = start_page(
        "The radar",
        1010,
        "The biggest pile is not the biggest problem",
        f"Big banks collect more complaints because they have more customers. Count complaints and "
        f"{f['drop']} is {f['drop_count']}. Divide by deposits and it falls to {f['drop_size']}, while "
        f"{f['top']} climbs from {f['top_count']} to 1st.",
    )
    one.panel(28, 208, 662, 694)
    one.words(
        44,
        220,
        400,
        60,
        run("Closer to the center means a higher place", 13, font="Tableau Semibold"),
        BREAK,
        run("Bigger dots have more complaints. Direction means nothing.", 10, MUTED),
        background=SHEET,
    )
    one.control(view, 500, 216, 176, 66, "list")
    one.chart("Radar", 44, 286, 630, 606)
    one.panel(706, 208, 466, 694)
    one.words(
        722,
        220,
        436,
        60,
        run("The same companies, two lists", 13, font="Tableau Semibold"),
        BREAK,
        run("Worse than its count suggests", 10, HAZARD, "Tableau Semibold"),
        run(GAP + "Better than its count suggests", 10, GREEN, "Tableau Semibold"),
        background=SHEET,
    )
    one.words(
        722,
        284,
        218,
        26,
        run("By complaint count", 10, MUTED, "Tableau Semibold"),
        background=SHEET,
    )
    one.words(
        992, 284, 166, 26, run("For its size", 10, MUTED, "Tableau Semibold"), background=SHEET
    )
    one.chart("Two lists", 722, 310, 436, 582)
    end_page(
        one,
        "Card lenders such as Bread Financial and Synchrony hold few deposits for their number of "
        "customers, which pushes them toward the center.",
        "Getting worse",
        "Next: getting worse",
        f["period"],
    )

    # Page 2
    two = start_page(
        "Getting worse",
        1560,
        f"{f['rising']} of {f['companies']} drew more complaints for their size",
        f"Complaints grew faster than deposits almost everywhere. {f['fastest']} rose most, by "
        f"{f['fastest_change']}, though from a low start: {f['fastest_before']} to {f['fastest_now']} per $1 billion. "
        f"Only {f['falling']} fell.",
    )
    two.panel(28, 208, 1144, 610)
    two.words(
        44,
        220,
        1000,
        56,
        run(
            "Complaints per $1 billion in deposits, a year ago and now", 13, font="Tableau Semibold"
        ),
        BREAK,
        run("Year before", 10, "#6f9488", "Tableau Semibold"),
        run(GAP + "Now, higher", 10, HAZARD, "Tableau Semibold"),
        run(GAP + "Now, lower", 10, GREEN, "Tableau Semibold"),
        run(GAP + "The scale is stretched, so small and large rates both fit.", 10, MUTED),
        background=SHEET,
    )
    two.chart("Year on year", 44, 280, 1112, 528)
    two.panel(28, 834, 1144, 614)
    two.words(
        44,
        846,
        1100,
        56,
        run("Every company against its own average, month by month", 13, font="Tableau Semibold"),
        BREAK,
        run(
            "Darker squares are busier months for that company. A yellow dot marks an unusual jump: at least "
            "1.5 times the expected number, and 50 more. Credit reporting is left out.",
            10,
            MUTED,
        ),
        background=SHEET,
    )
    two.chart("Month by month", 44, 906, 1112, 532)
    end_page(
        two,
        "Complaints to the CFPB are growing overall, so compare each company with the others before "
        "blaming it alone.",
        "What goes wrong",
        "Next: what goes wrong",
        f["period"],
    )

    # Page 3
    three = start_page(
        "What goes wrong",
        1110,
        "Nearly all reply on time. Far fewer make it right.",
        f"{f['prompt']} of {f['answering']} companies answered at least 99% of complaints on time. What the customer "
        f"gets differs far more: {f['relief']} closed {f['relief_share']} with money or another fix, and several "
        "mortgage and loan servicers almost none.",
    )
    three.panel(28, 208, 776, 794)
    three.words(
        44,
        220,
        744,
        56,
        run("What each company's complaints are about", 13, font="Tableau Semibold"),
        BREAK,
        run(
            "Share of its complaints in the latest 12 months. Most complaints at the top.",
            10,
            MUTED,
        ),
        background=SHEET,
    )
    three.chart("What people report", 44, 280, 744, 712)
    three.panel(820, 208, 352, 794)
    three.words(
        836,
        220,
        320,
        56,
        run("Closed with money or another fix", 13, font="Tableau Semibold"),
        BREAK,
        run("Share of closed complaints", 10, MUTED),
        background=SHEET,
    )
    three.chart("Who makes it right", 836, 280, 320, 712)
    end_page(
        three,
        "The CFPB records whether a reply was on time, not how many days it took. "
        f"{f['late']} was lowest, at {f['late_share']}. Rocket Mortgage includes Mr. Cooper.",
        "Where",
        "Next: where",
        f["period"],
    )

    # Page 4
    four = start_page(
        "Where",
        960,
        "The South speaks up most",
        f"{f['state']} files {f['state_rate']} complaints per 100,000 people, then {f['state_next']}. This counts every "
        f"company, and leaves out credit reporting at first because it is {f['credit']} of all complaints.",
    )
    four.panel(28, 208, 776, 644)
    four.words(
        44,
        220,
        480,
        56,
        run("Complaints per 100,000 people", 13, font="Tableau Semibold"),
        BREAK,
        run(
            "Every state is the same size, so small ones are not hidden. Darker is higher.",
            10,
            MUTED,
        ),
        background=SHEET,
    )
    four.control(product, 560, 216, 228, 56, "compact")
    four.chart("State tiles", 44, 284, 744, 558)
    four.panel(820, 208, 352, 644)
    four.words(
        836,
        220,
        320,
        56,
        run("The 15 highest", 13, font="Tableau Semibold"),
        BREAK,
        run("Complaints per 100,000 people", 10, MUTED),
        background=SHEET,
    )
    four.chart("Highest states", 836, 280, 320, 562)
    end_page(
        four,
        "A high rate can mean more problems, or more people who know where to complain.",
        "One company",
        "Next: one company",
        f["period"],
    )

    # Page 5
    five = start_page(
        "One company",
        1040,
        "Now look up yours",
        "Choose a company to see its place on each measure, its busiest months, what people complain about and how "
        "often they get something back.",
    )
    five.panel(28, 208, 440, 330)
    five.control(company, 44, 218, 408, 56, "compact")
    five.chart("Its record", 44, 284, 408, 244)
    five.panel(484, 208, 688, 330)
    five.words(
        500,
        220,
        656,
        50,
        run("Complaints each month", 13, font="Tableau Semibold"),
        BREAK,
        run("Without credit reporting. ", 10, MUTED),
        run("Unusual jump", 10, HAZARD, "Tableau Semibold"),
        background=SHEET,
    )
    five.chart("Its months", 500, 274, 656, 254)
    five.panel(28, 554, 440, 378)
    five.words(
        44,
        566,
        408,
        40,
        run("What the customer gets", 13, font="Tableau Semibold"),
        background=SHEET,
    )
    five.chart("Its answers", 44, 610, 408, 150)
    five.words(
        44,
        780,
        408,
        130,
        run(
            "For the same record updated every day, side-by-side comparisons and a classifier "
            "that reads your own complaint, visit complaint-radar-site.onrender.com",
            10,
            MUTED,
        ),
        background=SHEET,
    )
    five.panel(484, 554, 688, 378)
    five.words(
        500,
        566,
        656,
        50,
        run("What its complaints are about", 13, font="Tableau Semibold"),
        BREAK,
        run("Latest 12 months", 10, MUTED),
        background=SHEET,
    )
    five.chart("Its products", 500, 620, 656, 302)
    end_page(
        five,
        "Places run from most complaints for its size to fewest. Merged companies count as one.",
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


def workbook_xml(tables, types, choices, sheets, pages) -> str:
    sheet_windows = "".join(
        f'<window class="worksheet" hidden="true" name={quoteattr(s.name)}><cards /><simple-id uuid="{guid("window " + s.name)}" />'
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
        }
        for p in pages
    ]
    FOR_WEBSITE.write_text(
        json.dumps({"period": facts["period"], "pages": described_pages}, indent=2) + "\n"
    )
    print(f"{OUTPUT.name}: {len(pages)} pages, {len(sheets)} charts")
    for key, value in facts.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
