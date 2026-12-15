import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Bars } from "./Bars";
import dashboard from "./dashboard.json";
import {
  MEASURES,
  month,
  ordinal,
  place,
  ranked,
  rate,
  whole,
  type Companies,
  type MeasureId,
  type MonthRow,
  type Order,
  type Summary,
} from "./data";
import { findings } from "./findings";
import { MonthlyChart } from "./MonthlyChart";
import { Radar } from "./Radar";
import { RankingTable } from "./RankingTable";
import { companyLink, dashboardLink } from "./routes";
import { StateMap } from "./StateMap";

export function Home({ summary, companies }: { summary: Summary; companies: Companies }) {
  const [measureId, setMeasureId] = useState<MeasureId>("all_per_billion_deposits");
  const [order, setOrder] = useState<Order>("count");
  const [followed, setFollowed] = useState("JPMorgan Chase");
  const [touched, setTouched] = useState(false);

  // The page opens on the raw count, then moves once to show what size changes.
  useEffect(() => {
    const moves = window.matchMedia?.("(prefers-reduced-motion: no-preference)").matches;
    if (touched || !moves) return;
    const timer = setTimeout(() => setOrder("size"), 1800);
    return () => clearTimeout(timer);
  }, [touched]);

  const choose = (next: Order) => {
    setTouched(true);
    setOrder(next);
  };
  const follow = (company: string) => {
    setTouched(true);
    setFollowed(company);
  };

  const measure = MEASURES.find((m) => m.id === measureId)!;
  const byCount = useMemo(() => ranked(summary, measureId, "count"), [summary, measureId]);
  const bySize = useMemo(() => ranked(summary, measureId, "size"), [summary, measureId]);
  const rows = order === "count" ? byCount : bySize;
  const unranked = summary.rankings.filter((r) => r.measure === measureId && r.rank === null);
  // A company without a rank on this measure cannot be followed, so the largest takes its place.
  const company = byCount.find((row) => row.company === followed) ?? byCount[0];

  return (
    <main>
      <section className="lead">
        <div className="lead-inner">
        <div className="controls">
          <h1>The biggest pile is not the biggest problem</h1>
          <p className="opening">
            Big banks tend to collect more complaints: they have more customers. Adjust for size,
            and different names move to the center.
          </p>

          <fieldset className="switch">
            <legend>Place companies</legend>
            <label>
              <input
                type="radio"
                name="order"
                checked={order === "count"}
                onChange={() => choose("count")}
              />
              <span>By count</span>
            </label>
            <label>
              <input
                type="radio"
                name="order"
                checked={order === "size"}
                onChange={() => choose("size")}
              />
              <span>For its size</span>
            </label>
          </fieldset>

          <fieldset className="measures">
            <legend>Complaints about</legend>
            {MEASURES.map((m) => (
              <label key={m.id}>
                <input
                  type="radio"
                  name="measure"
                  checked={m.id === measureId}
                  onChange={() => {
                    setTouched(true);
                    setMeasureId(m.id);
                  }}
                />
                <span>{m.name}</span>
              </label>
            ))}
          </fieldset>

          {company && (
            <div className="company" aria-live="polite">
              <h2>{company.company}</h2>
              <p>
                <strong>{ordinal(place(byCount, company.company))}</strong> by count,{" "}
                <strong>{ordinal(place(bySize, company.company))}</strong> for its size, out of{" "}
                {byCount.length}.
              </p>
              <p>
                {whole(company.complaints)} {measure.complaints} and{" "}
                {measure.size(company.size_units)}: {rate(company.complaint_rate)}{" "}
                {measure.rateUnit}.
              </p>
              {company.has_spike_month && (
                <p>
                  One month holds a large share of its complaints, so read its change with care.
                </p>
              )}
              <p>
                <a href={companyLink(company.company)}>See its full record</a>
              </p>
            </div>
          )}
        </div>

        <figure className="scope">
          <Radar rows={rows} followed={company?.company ?? ""} onFollow={follow} />
          <figcaption>
            Closer to the center means a higher place, and the top five are coral. The rings mark the
            top 5, 10 and 15. Bigger
            dots have more complaints. Direction means nothing. Select a dot to follow it.
          </figcaption>
        </figure>
        </div>
      </section>

      <section className="list">
        <div className="list-top">
          <h2>The full list</h2>
          <p>
            {order === "count" ? "By complaint count" : "For its size"}, {month(summary.period_start)}{" "}
            to {month(summary.period_end)}. {measure.caution}
          </p>
        </div>
        <div className="sheet">
          <RankingTable
            rows={rows}
            order={order}
            rateUnit={measure.rateUnit}
            followed={company?.company ?? ""}
            onFollow={follow}
          />
          {unranked.length > 0 && (
            <details>
              <summary>
                {unranked.length} {unranked.length === 1 ? "company is" : "companies are"} not
                ranked here
              </summary>
              <ul>
                {unranked.map((row) => (
                  <li key={row.company}>
                    <strong>{row.company}:</strong> {row.not_ranked_reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </section>

      <Story summary={summary} companies={companies} />

      <section className="reading">
        <h2>Before you judge a bank</h2>
        <p>
          A complaint is one customer's account. The Consumer Financial Protection Bureau (CFPB)
          publishes complaints without checking every fact, so a high place is a reason to look
          closer, not proof of wrongdoing.
        </p>
        <p>
          Only large companies that could be matched to federal size records are included. Merged
          companies, such as Discover and Capital One, count as one.
        </p>
      </section>
    </main>
  );
}

/** Each chapter makes one point, shows it, says how to read it, then opens the full page. */
function Story({ summary, companies }: { summary: Summary; companies: Companies }) {
  const found = findings(summary);
  const where = dashboard.pages.find((page) => page.slug === "where")!;
  const together = allTogether(companies);
  const early = average(together.slice(0, 3));
  const late = average(together.slice(-3));
  const tallest = together.reduce((a, b) => (b.complaints > a.complaints ? b : a), together[0]!);

  const changes = ranked(summary, "all_per_billion_deposits", "size")
    .filter((row) => row.rate_change_pct !== null)
    .toSorted((a, b) => b.rate_change_pct! - a.rate_change_pct!)
    .map((row) => ({
      name: row.company,
      value: row.rate_change_pct!,
      label: `${row.rate_change_pct! > 0 ? "+" : ""}${Math.round(row.rate_change_pct!)}%`,
      tone: row.rate_change_pct! > 0 ? ("bad" as const) : undefined,
      href: companyLink(row.company),
    }));
  const fixes = summary.responses
    .toSorted((a, b) => b.relief_pct - a.relief_pct)
    .map((row) => ({
      name: row.company.replace(/ \(.*\)$/, ""),
      value: row.relief_pct,
      label: `${row.relief_pct.toFixed(0)}%`,
      href: companyLink(row.company),
    }));
  const few = fixes.length > 12;

  return (
    <section className="story" aria-label="What the complaints show">
      <Chapter
        title={found.find((f) => f.about === "change")?.title}
        text={found.find((f) => f.about === "change")?.text}
        how="Bars to the right drew more complaints for their size than a year ago. Bars to the left drew fewer."
        link={["See last year and this year side by side", "getting-worse"]}
      >
        <Bars rows={changes} caption="Change in complaints for their size, against the year before" />
      </Chapter>

      {together.length > 6 && (
        <Chapter
          title={`Together, complaints are ${(late / early).toFixed(1)} times what they were`}
          text={`All ${Object.keys(companies).length} companies drew about ${whole(early)} complaints a month from ${month(together[0]!.month)} to ${month(together[2]!.month)}, and ${whole(late)} in the latest three months. Credit reporting is left out.`}
          how={`Each point is one month. The tallest is ${month(tallest.month)}, when ${tallest.companies_jumping} companies had an unusual jump at once.`}
          link={["See every company month by month", "getting-worse"]}
        >
          <MonthlyChart company="All companies" history={together} height={320} />
        </Chapter>
      )}

      <Chapter
        title={found.find((f) => f.about === "replies")?.title}
        text={found.find((f) => f.about === "replies")?.text}
        how={`Each bar is the share of a company's closed complaints that ended with money or another fix.${few ? " Only the five highest and five lowest are shown." : ""}`}
        link={["See what people report, and who fixes it", "what-goes-wrong"]}
      >
        {few ? (
          <>
            <h3>Most fixes</h3>
            <Bars rows={fixes.slice(0, 5)} caption="The five highest shares of fixes" />
            <h3>Fewest fixes</h3>
            <Bars
              rows={fixes.slice(-5).map((row) => ({ ...row, tone: "bad" as const }))}
              most={fixes[0]!.value}
              caption="The five lowest shares of fixes"
            />
          </>
        ) : (
          <Bars rows={fixes} caption="Share of complaints closed with a fix" />
        )}
      </Chapter>

      <Chapter
        title={where.headline}
        text={where.lead}
        how="Every state is the same size, so small ones are not hidden. Darker means more complaints per 100,000 people. Point at a state to read it."
        link={["Explore the states by product", "where"]}
      >
        <StateMap />
      </Chapter>
    </section>
  );
}

function Chapter({
  title,
  text,
  how,
  link: [label, slug],
  children,
}: {
  title?: string;
  text?: string;
  how: string;
  link: [string, string];
  children: ReactNode;
}) {
  if (!title) return null;
  return (
    <article>
      <div>
        <h2>{title}</h2>
        <p>{text}</p>
        <p className="how">
          <strong>How to read it.</strong> {how}
        </p>
        <a className="action" href={dashboardLink(slug)}>
          {label}
        </a>
      </div>
      <div className="exhibit">{children}</div>
    </article>
  );
}

/** Every company added up, month by month. */
function allTogether(companies: Companies): MonthRow[] {
  const months = new Map<string, MonthRow>();
  for (const { history } of Object.values(companies)) {
    for (const row of history) {
      const sum = months.get(row.month);
      if (!sum) months.set(row.month, { ...row, is_jump: false, main_product: null });
      else {
        sum.complaints += row.complaints;
        sum.expected += row.expected;
        sum.companies_jumping = Math.max(sum.companies_jumping, row.companies_jumping);
      }
    }
  }
  return [...months.values()].sort((a, b) => a.month.localeCompare(b.month));
}

const average = (rows: MonthRow[]) =>
  rows.reduce((sum, row) => sum + row.complaints, 0) / Math.max(rows.length, 1);
