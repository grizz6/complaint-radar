import { ranked, whole, type Summary } from "./data";

export interface Finding {
  about: "change" | "replies";
  title: string;
  text: string;
}

/** Findings are worked out from the data, so they stay true when the numbers are updated. */
export function findings(summary: Summary): Finding[] {
  const found: Finding[] = [];

  const all = ranked(summary, "all_per_billion_deposits", "size");
  const compared = all.filter((row) => row.rate_change_pct !== null);
  const rising = compared.filter((row) => row.rate_change_pct! > 0);
  const fastest = compared.toSorted((a, b) => b.rate_change_pct! - a.rate_change_pct!)[0];
  if (fastest && fastest.rate_change_pct! > 0) {
    found.push({
      about: "change",
      title: `Complaint rates rose for ${rising.length} of ${compared.length} banks`,
      text: `After adjusting for size, ${fastest.company} rose fastest: ${whole(fastest.prior_complaints)} complaints became ${whole(fastest.complaints)} a year later.`,
    });
  }

  const replies = summary.responses.toSorted((a, b) => a.on_time_pct - b.on_time_pct);
  const most = replies.toSorted((a, b) => b.relief_pct - a.relief_pct)[0];
  if (most) {
    const none = replies.filter((row) => row.relief_pct < 1);
    const prompt = replies.filter((row) => row.on_time_pct >= 99).length;
    found.push({
      about: "replies",
      title: "Nearly all reply on time. Far fewer make it right.",
      text: `${prompt} of ${replies.length} companies answered at least 99% of complaints on time. What the customer gets differs far more: ${most.company} closed ${most.relief_pct.toFixed(0)}% with money or another fix, and ${none.length} companies closed under 1% that way.`,
    });
  }
  return found;
}
