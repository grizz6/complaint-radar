"""First-pass company crosswalk between CFPB, FDIC and HMDA (KICKOFF.md, Step 0.7).

CFPB names companies in free text (often the holding company), FDIC identifies bank charters by
CERT with holding company fields, and HMDA identifies lenders by LEI. This module normalizes names,
tries exact matches, then fuzzy matches with rapidfuzz token set ratio:

* score >= 92: candidate match
* 85 to 91: needs manual review
* below 85: unmatched

Token set ratio scores 100 whenever one name's tokens are a subset of the other's, so a one-word
name like "DISCOVER" can score 100 against "DISCOVER BANK" and also against unrelated names that
happen to contain that word. So a fuzzy match is only accepted automatically when, in addition to
a token set ratio of 92 or more, both names start with the same word and the token sort ratio is
at least 70. Ties on token set ratio are broken by token sort ratio. Everything else that scores
85 or more goes to review.

A weak (review) match on one side is dropped when the other side has an accepted match: for
example, Navy Federal Credit Union matches HMDA exactly but is not FDIC-insured, so its fuzzy FDIC
candidate is ignored rather than holding the whole row for review.
"""

from __future__ import annotations

import csv
import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import duckdb
import polars as pl
import yaml
from rapidfuzz import fuzz, process

from complaint_radar.config import PROCESSED_DIR, REFERENCE_DIR, SAMPLES_DIR
from complaint_radar.validate.checks import parquet_rel

log = logging.getLogger(__name__)

OVERRIDES_PATH = Path(__file__).with_name("crosswalk_overrides.yaml")

TOP_N = 100
WINDOW_MONTHS = 24
MATCH = 92
REVIEW = 85
SORT_GUARD = 70

# Suffixes from KICKOFF.md plus close variants (COMPANY, LTD, LP, NA) seen in the data.
SUFFIXES = {
    "INC",
    "LLC",
    "CORP",
    "CORPORATION",
    "CO",
    "COMPANY",
    "NA",
    "BANCORP",
    "BCORP",  # FDIC abbreviation of BANCORP
    "BANCORPORATION",
    "BANCSHARES",
    "HOLDINGS",
    "HOLDING",
    "THE",
    "LTD",
    "LP",
}
PHRASES = ("NATIONAL ASSOCIATION",)
ABBREVIATIONS = {"FINL": "FINANCIAL", "ASSN": "ASSOCIATION"}  # FDIC abbreviates these
SHORT_NAME = 3  # exact matches on normalized names this short or shorter go to review

# The three nationwide credit reporting companies are not lenders, so coverage is also reported
# without them.
CREDIT_BUREAU_PREFIXES = ("TRANSUNION", "EQUIFAX", "EXPERIAN")


def normalize(name: str | None) -> str:
    """Uppercase, drop periods (so U.S. becomes US), turn other punctuation into spaces,
    then remove legal suffixes."""
    if not name:
        return ""
    text = name.upper().replace(".", "").replace("'", "")
    text = re.sub(r"[^A-Z0-9 ]+", " ", text)
    for phrase in PHRASES:
        text = re.sub(rf"\b{phrase}\b", " ", text)
    tokens = [ABBREVIATIONS.get(t, t) for t in text.split()]
    tokens = [t for t in tokens if t not in SUFFIXES]
    # Join runs of single letters so "U S" (FDIC spelling) and "US" (CFPB spelling) agree.
    return re.sub(r"\b([A-Z0-9]) (?=[A-Z0-9]\b)", r"\1", " ".join(tokens))


@dataclass
class Match:
    target: str  # normalized name that matched
    score: float
    method: str  # exact or fuzzy
    needs_review: bool


def best_match(name: str, choices: list[str]) -> Match | None:
    """Exact match first, then fuzzy token set ratio with tie-breaking and the guards above."""
    if not name:
        return None
    if name in choices:
        return Match(name, 100.0, "exact", len(name.replace(" ", "")) <= SHORT_NAME)
    hits = process.extract(
        name, choices, scorer=fuzz.token_set_ratio, score_cutoff=REVIEW, limit=25
    )
    if not hits:
        return None
    first = name.split()[0]
    ranked = [
        (score, target.split()[0] == first, fuzz.token_sort_ratio(name, target), target)
        for target, score, _ in hits
    ]
    score, same_first, sort_score, target = max(ranked)
    accepted = score >= MATCH and same_first and sort_score >= SORT_GUARD
    return Match(target, float(score), "fuzzy", not accepted)


def top_companies(con: duckdb.DuckDBPyConnection) -> tuple[list[tuple[str, int]], int, str, str]:
    """Top companies by complaints in the last 24 months, total complaints in that window."""
    rel = parquet_rel(PROCESSED_DIR / "cfpb_complaints")
    end = con.execute(f"SELECT max(date_received) FROM {rel}").fetchone()[0]
    start = con.execute(
        f"SELECT (DATE '{end}' - INTERVAL {WINDOW_MONTHS} MONTH + INTERVAL 1 DAY)::DATE"
    ).fetchone()[0]
    where = f"date_received BETWEEN DATE '{start}' AND DATE '{end}'"
    total = con.execute(f"SELECT count(*) FROM {rel} WHERE {where}").fetchone()[0]
    rows = con.execute(
        f"SELECT company, count(*) FROM {rel} WHERE {where} GROUP BY 1 ORDER BY 2 DESC, 1 "
        f"LIMIT {TOP_N}"
    ).fetchall()
    return rows, total, str(start), str(end)


def fdic_index(con: duckdb.DuckDBPyConnection) -> tuple[dict[str, set[str]], dict[str, dict]]:
    """Map normalized bank and holding company names to holding company groups.

    A group is keyed by the holding company RSSD id, or by the bank's CERT when it has no
    holding company. Returns (normalized name -> group keys, group key -> group info).
    """
    rel = parquet_rel(PROCESSED_DIR / "fdic/institutions.parquet")
    rows = con.execute(f"SELECT CERT, NAME, NAMEHCR, RSSDHCR, ASSET, DEP FROM {rel}").fetchall()
    groups: dict[str, dict] = {}
    names: dict[str, set[str]] = defaultdict(set)
    for cert, bank, hc_name, hc_id, asset, dep in rows:
        has_hc = hc_id not in (None, "", "0", 0) and hc_name
        key = f"HC{hc_id}" if has_hc else f"CERT{cert}"
        group = groups.setdefault(
            key,
            {
                "holding": hc_name if has_hc else bank,
                "certs": [],
                "banks": [],
                "asset": 0,
                "dep": 0,
            },
        )
        group["certs"].append(str(cert))
        group["banks"].append(bank)
        group["asset"] += asset or 0
        group["dep"] += dep or 0
        names[normalize(bank)].add(key)
        if has_hc:
            names[normalize(hc_name)].add(key)
    names.pop("", None)
    return names, groups


def load_overrides(path: Path = OVERRIDES_PATH) -> dict[str, dict]:
    """Manual decisions keyed by exact CFPB company name (see crosswalk_overrides.yaml)."""
    entries = yaml.safe_load(path.read_text())["overrides"]
    out: dict[str, dict] = {}
    for entry in entries:
        name, action = entry["cfpb_company"], entry["action"]
        if action not in ("match", "exclude"):
            raise ValueError(f"Unknown action {action!r} for {name}")
        if action == "match" and not (entry.get("fdic_certs") or entry.get("hmda_leis")):
            raise ValueError(f"Override for {name} matches nothing")
        if name in out:
            raise ValueError(f"Duplicate override for {name}")
        out[name] = {
            "action": action,
            "fdic_certs": [str(c) for c in entry.get("fdic_certs") or []],
            "hmda_leis": [str(lei) for lei in entry.get("hmda_leis") or []],
        }
    return out


def apply_override(
    row: dict,
    override: dict,
    groups: dict[str, dict],
    hmda_names: dict[str, set[str]],
) -> dict:
    """Replace a row's match with a manual decision, rolling charters up to holding companies."""
    blank = {
        "fdic_holding_company": "",
        "fdic_certs": "",
        "fdic_total_assets_thousands": "",
        "hmda_leis": "",
        "fdic_matched_name": "",
        "hmda_matched_name": "",
        "match_score": "",
        "needs_review": False,
    }
    if override["action"] == "exclude":
        return {**row, **blank, "match_method": "excluded"}
    cert_group = {cert: key for key, g in groups.items() for cert in g["certs"]}
    known_leis = set().union(*hmda_names.values()) if hmda_names else set()
    missing = [c for c in override["fdic_certs"] if c not in cert_group]
    missing += [lei for lei in override["hmda_leis"] if lei not in known_leis]
    if missing:
        raise ValueError(f"Override for {row['cfpb_company']} names unknown IDs: {missing}")
    keys = list(dict.fromkeys(cert_group[c] for c in override["fdic_certs"]))
    chosen = [groups[k] for k in keys]
    leis = set(override["hmda_leis"])
    for group in chosen:
        for bank in group["banks"]:
            leis |= hmda_names.get(normalize(bank), set())
    methods = (["fdic:override"] if chosen else []) + (["hmda:override"] if leis else [])
    return {
        **row,
        **blank,
        "fdic_holding_company": "; ".join(g["holding"] for g in chosen),
        "fdic_certs": ";".join(c for g in chosen for c in g["certs"]),
        "fdic_total_assets_thousands": sum(g["asset"] for g in chosen) if chosen else "",
        "hmda_leis": ";".join(sorted(leis)),
        "match_method": ";".join(methods),
    }


def hmda_index(con: duckdb.DuckDBPyConnection) -> dict[str, set[str]]:
    """Normalized HMDA filer name -> LEIs (2024 and 2025 filers)."""
    rel = parquet_rel(PROCESSED_DIR / "hmda/filers.parquet")
    index: dict[str, set[str]] = defaultdict(set)
    for lei, name in con.execute(f"SELECT DISTINCT lei, name FROM {rel}").fetchall():
        index[normalize(name)].add(lei)
    index.pop("", None)
    return index


def build() -> dict[str, object]:
    con = duckdb.connect()
    companies, window_total, start, end = top_companies(con)
    fdic_names, groups = fdic_index(con)
    hmda_names = hmda_index(con)
    fdic_choices, hmda_choices = list(fdic_names), list(hmda_names)
    overrides = load_overrides()

    rows, review_rows = [], []
    for company, complaints in companies:
        norm = normalize(company)
        f = best_match(norm, fdic_choices)
        h = best_match(norm, hmda_choices)
        f_ok, h_ok = f is not None and not f.needs_review, h is not None and not h.needs_review
        if f and f.needs_review and h_ok:
            f = None
        if h and h.needs_review and f_ok:
            h = None

        group_keys = sorted(fdic_names[f.target]) if f else []
        # When several groups share a name, keep the largest by assets.
        group_key = max(group_keys, key=lambda k: groups[k]["asset"]) if group_keys else None
        group = groups.get(group_key) if group_key else None

        leis = set(hmda_names[h.target]) if h else set()
        if group and not (f and f.needs_review):
            # Roll up: HMDA filers whose name exactly matches a bank in the holding group.
            for bank in group["banks"]:
                leis |= hmda_names.get(normalize(bank), set())

        methods, scores, review = [], [], False
        for label, m in (("fdic", f), ("hmda", h)):
            if m:
                methods.append(f"{label}:{m.method}")
                scores.append(m.score)
                review |= m.needs_review
        row = {
            "cfpb_company": company,
            "complaints_24m": complaints,
            "fdic_holding_company": group["holding"] if group else "",
            "fdic_certs": ";".join(group["certs"]) if group else "",
            "fdic_total_assets_thousands": group["asset"] if group else "",
            "hmda_leis": ";".join(sorted(leis)),
            "fdic_matched_name": f.target if f else "",
            "hmda_matched_name": h.target if h else "",
            "match_method": ";".join(methods) or "unmatched",
            "match_score": max(scores) if scores else "",
            "needs_review": review,
        }
        if company in overrides:
            row = apply_override(row, overrides[company], groups, hmda_names)
            review = False
        rows.append(row)
        if review:
            for label, choices in (("fdic", fdic_choices), ("hmda", hmda_choices)):
                for target, score, _ in process.extract(
                    norm, choices, scorer=fuzz.token_set_ratio, limit=3
                ):
                    review_rows.append(
                        {
                            "cfpb_company": company,
                            "normalized": norm,
                            "source": label,
                            "candidate": target,
                            "token_set_ratio": round(score, 1),
                            "token_sort_ratio": round(fuzz.token_sort_ratio(norm, target), 1),
                        }
                    )

    REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    _write_csv(REFERENCE_DIR / "company_crosswalk.csv", rows)
    _write_csv(REFERENCE_DIR / "crosswalk_review.csv", review_rows)
    unused = sorted(set(overrides) - {r["cfpb_company"] for r in rows})
    if unused:
        log.warning("Overrides not in the current top %d: %s", TOP_N, unused)

    def is_match(r: dict) -> bool:
        return r["match_method"] not in ("unmatched", "excluded") and not r["needs_review"]

    matched = [r for r in rows if is_match(r)]
    top_total = sum(r["complaints_24m"] for r in rows)
    matched_total = sum(r["complaints_24m"] for r in matched)
    summary = {
        "window": f"{start} to {end}",
        "window_complaints": window_total,
        "top_n_complaints": top_total,
        "matched_companies": len(matched),
        "review_companies": sum(1 for r in rows if r["needs_review"]),
        "excluded_companies": sum(1 for r in rows if r["match_method"] == "excluded"),
        "override_companies": sum(1 for r in rows if r["cfpb_company"] in overrides),
        "unmatched_companies": sum(1 for r in rows if r["match_method"] == "unmatched"),
        "fdic_matched": sum(1 for r in matched if r["fdic_certs"]),
        "hmda_matched": sum(1 for r in matched if r["hmda_leis"]),
        "matched_complaints": matched_total,
        "matched_share_of_top_n": matched_total / top_total if top_total else 0,
        "matched_share_of_window": matched_total / window_total if window_total else 0,
    }
    bureau_total = sum(
        r["complaints_24m"]
        for r in rows
        if normalize(r["cfpb_company"]).startswith(CREDIT_BUREAU_PREFIXES)
    )
    non_bureau = window_total - bureau_total
    summary["credit_bureau_complaints"] = bureau_total
    summary["matched_share_of_window_excl_bureaus"] = (
        matched_total / non_bureau if non_bureau else 0
    )
    con.close()
    return summary


def _write_csv(path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def company_members(
    rows: list[dict], mergers: list[dict], display_names: dict[str, str]
) -> list[dict[str, str]]:
    """Every accepted company's identifiers in the three sources, one per row.

    A merged bank's name, charter and lenders move to the company it became part of.
    """
    matched = {
        r["cfpb_company"]: r
        for r in rows
        if r["match_method"] not in ("unmatched", "excluded") and not r["needs_review"]
    }
    into = {m["cfpb_company"]: m["into"] for m in mergers if "cfpb_company" in m}
    unknown = sorted({m["into"] for m in mergers} - set(matched))
    if unknown:
        raise ValueError(f"Mergers point to companies without a match: {unknown}")
    members: set[tuple[str, str, str]] = set()
    for name, row in matched.items():
        parent = into.get(name, name)
        members.add((parent, "cfpb_company", name))
        members |= {(parent, "fdic_cert", c) for c in row["fdic_certs"].split(";") if c}
        members |= {(parent, "hmda_lei", lei) for lei in row["hmda_leis"].split(";") if lei}
    for merger in mergers:
        for kind in ("cfpb_company", "fdic_cert", "hmda_lei"):
            if kind in merger:
                members.add((merger["into"], kind, str(merger[kind])))
    unnamed = sorted({parent for parent, _, _ in members} - set(display_names))
    if unnamed:
        raise ValueError(f"Add display names for: {unnamed}")
    owners: dict[tuple[str, str], str] = {}
    for parent, kind, member in sorted(members):
        if owners.setdefault((kind, member), parent) != parent:
            raise ValueError(f"{kind} {member} belongs to two companies")
    return [
        {"company": display_names[parent], "member_type": kind, "member_id": member}
        for parent, kind, member in sorted(members)
    ]


def write_members(members: list[dict[str, str]]) -> None:
    """Publish the members for dbt, plus the small copies that CI uses."""
    out = PROCESSED_DIR / "company_members" / "company_members.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    frame = pl.DataFrame(members)
    frame.write_parquet(out)
    frame.write_parquet(SAMPLES_DIR / "company_members.parquet")
    certs = frame.filter(pl.col("member_type") == "fdic_cert")["member_id"].cast(pl.Int64)
    pl.read_parquet(PROCESSED_DIR / "fdic" / "financials.parquet").filter(
        pl.col("CERT").is_in(certs.implode())
    ).sort("CERT", "REPDTE").write_parquet(SAMPLES_DIR / "fdic_financials_sample.parquet")


def run() -> dict[str, object]:
    summary = build()
    decisions = yaml.safe_load(OVERRIDES_PATH.read_text())
    with (REFERENCE_DIR / "company_crosswalk.csv").open(newline="") as fh:
        rows = [{**r, "needs_review": r["needs_review"] == "True"} for r in csv.DictReader(fh)]
    members = company_members(
        rows, decisions["mergers"] + decisions["also_owned"], decisions["display_names"]
    )
    write_members(members)
    summary["companies_after_mergers"] = len({m["company"] for m in members})
    for key, value in summary.items():
        log.info("%s: %s", key, value)
    return summary
