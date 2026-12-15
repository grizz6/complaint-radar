import {
  change,
  MEASURES,
  ordinal,
  place,
  ranked,
  rate,
  type MeasureId,
  type Ranking,
  type Summary,
} from "./data";

/** One company on the three questions the site asks of everyone. */
export interface Point {
  company: string;
  complaints: number;
  /** Change in its complaint rate against the year before, in percent. */
  change: number;
  /** Share of closed complaints that ended with money or another fix, in percent. */
  fixes: number;
}

export interface Field {
  points: Point[];
  middleChange: number;
  middleFixes: number;
  /** Rising faster than the middle company, and fixing less often: the corner to worry about. */
  worry: Point[];
}

export function median(values: number[]): number {
  const sorted = values.toSorted((a, b) => a - b);
  const half = sorted.length >> 1;
  return sorted.length % 2 ? sorted[half]! : (sorted[half - 1]! + sorted[half]!) / 2;
}

/** Puts every ranked company on two axes, with the middle company as the dividing line. */
export function field(summary: Summary): Field {
  const points = ranked(summary, "all_per_billion_deposits", "size").flatMap((row) => {
    const reply = summary.responses.find((r) => r.company === row.company);
    if (!reply || row.rate_change_pct === null) return [];
    return {
      company: row.company,
      complaints: row.complaints,
      change: row.rate_change_pct,
      fixes: reply.relief_pct,
    };
  });
  if (points.length === 0) return { points, middleChange: 0, middleFixes: 0, worry: [] };
  const middleChange = median(points.map((p) => p.change));
  const middleFixes = median(points.map((p) => p.fixes));
  const worry = points
    .filter((p) => p.change > middleChange && p.fixes < middleFixes)
    .sort((a, b) => b.complaints - a.complaints);
  return { points, middleChange, middleFixes, worry };
}

export interface Scale {
  title: string;
  /** Every company with a value, so one can be seen among the rest. */
  values: { company: string; value: number }[];
  say: (value: number) => string;
  /** Said for a company with no value. */
  missing: (company: string) => string;
  low: string;
  high: string;
  stretched?: boolean;
}

/** The measure that suits a company: deposits for banks, home loans for mortgage lenders. */
export function ownMeasure(summary: Summary, company: string): MeasureId | undefined {
  return MEASURES.find(({ id }) => place(ranked(summary, id, "size"), company) > 0)?.id;
}

/** The companies a fix rate is compared with: those ranked on the same measure, or everyone. */
function peers(summary: Summary, measureId: MeasureId | undefined, chosen: string[]) {
  const names = measureId ? ranked(summary, measureId, "size").map((r) => r.company) : [];
  const together = chosen.every((company) => names.includes(company));
  return summary.responses.filter((r) => !together || names.includes(r.company));
}

export function scales(summary: Summary, measureId: MeasureId, chosen: string[]): Scale[] {
  const measure = MEASURES.find((m) => m.id === measureId)!;
  const rows = ranked(summary, measureId, "size");
  const why = (company: string) =>
    summary.rankings.find((r) => r.company === company && r.measure === measureId)
      ?.not_ranked_reason ?? "No size figure for this measure";
  return [
    {
      title: measure.name === "All complaints" ? "Complaints for its size" : `${measure.name} complaints for its size`,
      values: rows.map((r) => ({ company: r.company, value: r.complaint_rate })),
      say: (v) => `${rate(v)} ${measure.rateUnit}`,
      missing: (company) => `Not ranked: ${why(company)}`,
      low: "Fewer",
      high: "More",
      stretched: true,
    },
    {
      title: "Change in a year",
      values: rows
        .filter((r): r is Ranking & { rate_change_pct: number } => r.rate_change_pct !== null)
        .map((r) => ({ company: r.company, value: r.rate_change_pct })),
      say: (v) => change(v),
      missing: () => "No earlier rate to compare with",
      low: "Falling",
      high: "Rising",
    },
    {
      title: "Gives money back or a fix",
      values: peers(summary, measureId, chosen).map((r) => ({
        company: r.company,
        value: r.relief_pct,
      })),
      say: (v) => `${v.toFixed(0)}% of closed complaints`,
      missing: () => "No closed complaints",
      low: "Rarely",
      high: "Often",
    },
  ];
}

/** One plain sentence that joins the three measures, or the reason there is none. */
export function verdict(summary: Summary, company: string): string {
  const id = ownMeasure(summary, company);
  const reply = summary.responses.find((r) => r.company === company);
  const fixes = reply
    ? reply.relief_pct > median(peers(summary, id, [company]).map((r) => r.relief_pct))
      ? "it gives money back more often than most"
      : "it gives money back less often than most"
    : "";
  if (!id) return fixes ? `It cannot be ranked for its size, but ${fixes}.` : "It cannot be ranked for its size.";
  const rows = ranked(summary, id, "size");
  const at = place(rows, company);
  const row = rows[at - 1]!;
  const third = rows.length / 3;
  const kind = id === "mortgage_per_1000_loans" ? "mortgage complaints" : "complaints";
  const many = at <= third ? `draws many ${kind}` : at > rows.length - third ? `draws few ${kind}` : `draws a middling number of ${kind}`;
  const changes = rows.flatMap((r) => r.rate_change_pct ?? []);
  const pace =
    row.rate_change_pct === null
      ? ""
      : row.rate_change_pct <= 0
        ? "the rate is falling"
        : row.rate_change_pct > median(changes)
          ? "the rate is rising faster than most"
          : "the rate is rising slower than most";
  const parts = [`${many} for its size (${ordinal(at)} of ${rows.length})`, pace, fixes].filter(Boolean);
  const last = parts.pop();
  return `It ${parts.join(", ")}${parts.length > 1 ? "," : ""} and ${last}.`;
}
