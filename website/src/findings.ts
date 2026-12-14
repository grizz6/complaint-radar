import { ranked, rate, share, whole, type Summary } from "./data";

export interface Finding {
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
      title: `Complaint rates rose for ${rising.length} of ${compared.length} banks`,
      text: `After adjusting for size, ${fastest.company} rose fastest: ${whole(fastest.prior_complaints)} complaints became ${whole(fastest.complaints)} a year later.`,
    });
  }

  const [first, second] = ranked(summary, "checking_per_billion_deposits", "size");
  if (first && second) {
    found.push({
      title: `${first.company} has the highest rate for everyday banking`,
      text: `It drew ${rate(first.complaint_rate)} checking and savings complaints per $1 billion in deposits. Next is ${second.company}, with ${rate(second.complaint_rate)}.`,
    });
  }

  const replies = summary.responses.toSorted((a, b) => a.on_time_pct - b.on_time_pct);
  const slowest = replies[0];
  if (slowest) {
    const prompt = replies.filter((row) => row.on_time_pct >= 99).length;
    found.push({
      title: "Nearly everyone replies on time",
      text: `${prompt} of ${replies.length} companies answered at least 99% of complaints on time. ${slowest.company} was lowest, at ${share(slowest.on_time_pct)}. The federal data does not say how many days a reply took.`,
    });
  }
  return found;
}
