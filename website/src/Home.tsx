import { useEffect, useMemo, useState } from "react";
import {
  companyNames,
  MEASURES,
  month,
  ordinal,
  place,
  ranked,
  type MeasureId,
  type Order,
  type Summary,
} from "./data";
import { Quadrant, signed } from "./Quadrant";
import { Radar } from "./Radar";
import { RankingTable } from "./RankingTable";
import { companyLink, dashboardLink, slugOf } from "./routes";
import { field } from "./standing";

const MAIN: MeasureId = "all_per_billion_deposits";

/** One bank is chosen once, and every part of the page shows where it stands. */
export function Home({
  summary,
  slug = null,
  chosen = null,
  onChoose,
}: {
  summary: Summary;
  /** A bank named in the address. */
  slug?: string | null;
  /** A bank chosen on another page. */
  chosen?: string | null;
  onChoose?: (company: string) => void;
}) {
  const asked = companyNames(summary).find((name) => slugOf(name) === slug) ?? chosen ?? undefined;
  const [order, setOrder] = useState<Order>(asked ? "size" : "count");
  const [followed, setFollowed] = useState(asked ?? "JPMorgan Chase");
  const [touched, setTouched] = useState(asked !== undefined);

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
    onChoose?.(company);
  };

  const byCount = useMemo(() => ranked(summary, MAIN, "count"), [summary]);
  const bySize = useMemo(() => ranked(summary, MAIN, "size"), [summary]);
  const space = useMemo(() => field(summary), [summary]);
  // A company without a rank cannot be on the radar, so the largest takes its place.
  const company = (byCount.find((row) => row.company === followed) ?? byCount[0])?.company ?? "";
  const point = space.points.find((p) => p.company === company);

  return (
    <main>
      <section className="lead">
        <div className="lead-inner">
          <div className="controls">
            <h1>The biggest pile is not the biggest problem</h1>
            <p className="opening">
              Big banks tend to collect more complaints. Adjust for size, and different names move
              to the center.
            </p>
            <fieldset className="switch">
              <legend>Place banks</legend>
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
            <div className="company" aria-live="polite">
              <h2>{company}</h2>
              <p>
                {ordinal(place(byCount, company))} by count, {ordinal(place(bySize, company))} for
                its size, out of {byCount.length}.
              </p>
              <a href={companyLink(company)}>See its record</a>
            </div>
          </div>
          <figure className="scope">
            <Radar
              rows={order === "count" ? byCount : bySize}
              followed={company}
              onFollow={follow}
            />
            <figcaption>
              The closer to the center, the more complaints. Select a bank to follow it down the
              page.
            </figcaption>
          </figure>
        </div>
      </section>

      {space.points.length > 2 && (
        <section className="second">
          <div className="second-text">
            <h2>{headline(space.worry.length)}</h2>
            <p>
              A rising rate is one thing. Rarely putting it right is another. The shaded corner
              holds the banks that do worse than the middle bank on both.
            </p>
            {point && (
              <p className="company" aria-live="polite">
                <strong>{company}</strong> is {signed(point.change)} in a year and closes{" "}
                {point.fixes.toFixed(0)}% of complaints with money or another fix. The middle bank
                is {signed(space.middleChange)}, with {space.middleFixes.toFixed(0)}%.
              </p>
            )}
            <a href={dashboardLink("who-fixes-it")}>See what their customers complain about</a>
          </div>
          <Quadrant field={space} followed={company} onFollow={follow} />
        </section>
      )}

      <FullList summary={summary} order={order} followed={company} onFollow={follow} />

      <p className="caution">
        A complaint is one customer's account, not proof of wrongdoing. Card lenders such as Bread
        Financial hold few deposits for their number of customers, so they rank high for their size.
        Complaints from {month(summary.period_start)} to {month(summary.period_end)}.
      </p>
    </main>
  );
}

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];

function headline(n: number): string {
  if (n === 0) return "No bank is both rising faster and fixing less";
  return `${WORDS[n] ?? n} ${n === 1 ? "bank is" : "banks are"} getting worse and fixing less`;
}

/** Every number behind the two pictures, closed until someone wants it. */
function FullList({
  summary,
  order,
  followed,
  onFollow,
}: {
  summary: Summary;
  order: Order;
  followed: string;
  onFollow: (company: string) => void;
}) {
  const [measureId, setMeasureId] = useState<MeasureId>(MAIN);
  const measure = MEASURES.find((m) => m.id === measureId)!;
  const unranked = summary.rankings.filter((r) => r.measure === measureId && r.rank === null);
  return (
    <details className="list">
      <summary>All the numbers</summary>
      <fieldset className="measures">
        <legend>Complaints about</legend>
        {MEASURES.map((m) => (
          <label key={m.id}>
            <input
              type="radio"
              name="measure"
              checked={m.id === measureId}
              onChange={() => setMeasureId(m.id)}
            />
            <span>{m.name}</span>
          </label>
        ))}
      </fieldset>
      <div className="sheet">
        <RankingTable
          rows={ranked(summary, measureId, order)}
          order={order}
          rateUnit={measure.rateUnit}
          fixes={new Map(summary.responses.map((r) => [r.company, r.relief_pct]))}
          followed={followed}
          onFollow={onFollow}
        />
        <p className="note">{measure.caution}</p>
        {unranked.length > 0 && (
          <ul className="note unranked">
            {unranked.map((row) => (
              <li key={row.company}>
                {row.company} is not ranked: {row.not_ranked_reason}
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}
