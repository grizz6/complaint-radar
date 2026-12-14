export type MeasureId =
  | "all_per_billion_deposits"
  | "checking_per_billion_deposits"
  | "mortgage_per_1000_loans";

export type Order = "count" | "size";

/** The shape of summary.json, written by `complaint-radar website-data`. */
export interface Ranking {
  company: string;
  measure: MeasureId;
  complaints: number;
  prior_complaints: number;
  size_units: number;
  complaint_rate: number;
  rate_change_pct: number | null;
  has_spike_month: boolean;
  rank: number | null;
  not_ranked_reason: string | null;
}

export interface Summary {
  period_start: string;
  period_end: string;
  rankings: Ranking[];
  responses: { company: string; closed_complaints: number; on_time_pct: number }[];
}

interface Measure {
  id: MeasureId;
  name: string;
  complaints: string;
  rateUnit: string;
  size: (units: number) => string;
  caution: string;
}

export const MEASURES: Measure[] = [
  {
    id: "all_per_billion_deposits",
    name: "All complaints",
    complaints: "complaints",
    rateUnit: "per $1 billion in deposits",
    size: deposits,
    caution:
      "Card lenders such as Bread Financial and Synchrony hold few deposits for the number of customers they serve, which pushes them up this list. Checking and savings compares banks more evenly.",
  },
  {
    id: "checking_per_billion_deposits",
    name: "Checking and savings",
    complaints: "checking and savings complaints",
    rateUnit: "per $1 billion in deposits",
    size: deposits,
    caution:
      "Banks with many small accounts tend to get more complaints per dollar than banks with a few large ones.",
  },
  {
    id: "mortgage_per_1000_loans",
    name: "Mortgages",
    complaints: "mortgage complaints",
    rateUnit: "per 1,000 home loans made",
    size: (units) => `${whole(units * 1000)} home loans made`,
    caution:
      "Size is the number of home loans made. Lenders that also collect payments on many older loans look worse here.",
  },
];

/** The companies with a rank, in the chosen order. */
export function ranked(summary: Summary, measure: MeasureId, order: Order): Ranking[] {
  const value = (row: Ranking) => (order === "count" ? row.complaints : row.complaint_rate);
  return summary.rankings
    .filter((row) => row.measure === measure && row.rank !== null)
    .sort((a, b) => value(b) - value(a) || a.company.localeCompare(b.company));
}

export function place(rows: Ranking[], company: string): number {
  return rows.findIndex((row) => row.company === company) + 1;
}

export function ordinal(n: number): string {
  const teen = n % 100 >= 11 && n % 100 <= 13;
  return `${n}${teen ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th")}`;
}

export function whole(n: number): string {
  return Math.round(n).toLocaleString("en-US");
}

export function rate(n: number): string {
  return n >= 100 ? whole(n) : n.toFixed(1);
}

export function change(pct: number | null): string {
  if (pct === null) return "No earlier data";
  const rounded = Math.round(pct);
  if (rounded === 0) return "No change";
  return `${rounded > 0 ? "Up" : "Down"} ${Math.abs(rounded)}%`;
}

export function month(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

function deposits(billions: number): string {
  return billions >= 1000
    ? `$${(billions / 1000).toFixed(1)} trillion in deposits`
    : `$${billions.toFixed(billions < 100 ? 1 : 0)} billion in deposits`;
}
