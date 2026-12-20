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
import dashboard from "./dashboard.json";
import { AskBar } from "./AskBox";
import { Sorter } from "./Model";
import { Quadrant, signed } from "./Quadrant";
import { Radar, type Side } from "./Radar";
import { RankingTable } from "./RankingTable";
import { companyLink, dashboardLink, slugOf } from "./routes";
import { field } from "./standing";

const MAIN: MeasureId = "all_per_billion_deposits";

/** Three ways to place the banks. Card lending is the fairer size for card lenders. */
type View = Order | "cards";
const CARDS = dashboard.cards;
// How far some banks turn (in degrees) so that no name covers a neighbor. Found by a search for the
// smallest turns that clear every overlap.
const TURNED: Record<View, Record<string, number>> = {
  count: {
    Citibank: 11,
    "Capital One": -7,
    "Bank of America": -8,
    "U.S. Bank": 3,
    "Santander US": -1,
  },
  size: { "Bread Financial": -15, Ally: 2, "Fifth Third": 1 },
  cards: { "TD Bank US": -12, Synchrony: 5 },
};
// On a phone the names are larger, so these move beside their dots. Found by trying every placement
// of the names a phone shows, at widths from 320 to 576 pixels.
const SIDES: Record<View, Record<string, Side>> = {
  count: { "Bank of America": "right", Citibank: "left", "JPMorgan Chase": "right" },
  size: { Synchrony: "left" },
  cards: {},
};
const VIEWS: { id: View; name: string }[] = [
  { id: "count", name: "By count" },
  { id: "size", name: "By deposits" },
  { id: "cards", name: "By cards" },
];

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
  const [view, setView] = useState<View>(asked ? "size" : "count");
  const order: Order = view === "count" ? "count" : "size";
  const [followed, setFollowed] = useState(asked ?? "JPMorgan Chase");
  const [touched, setTouched] = useState(asked !== undefined);

  // The page opens on the raw count, then moves once to show what size changes.
  useEffect(() => {
    const moves = window.matchMedia?.("(prefers-reduced-motion: no-preference)").matches;
    if (touched || !moves) return;
    const timer = setTimeout(() => setView("size"), 1800);
    return () => clearTimeout(timer);
  }, [touched]);

  const choose = (next: View) => {
    setTouched(true);
    setView(next);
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
  const card = CARDS.findIndex((row) => row.company === company);
  const point = space.points.find((p) => p.company === company);

  return (
    <main>
      <section className="lead">
        <div className="lead-inner">
          <div className="lead-text">
            <h1>Which banks have a complaint problem?</h1>
            <p className="opening">
              The biggest banks collect the most complaints because they have the most customers.
              Adjust for size, and different names stand out.
            </p>
            <AskBar />
          </div>
          <div className="stage">
            <div className="stage-head">
              <h2>Closer to the center means more complaints</h2>
              <fieldset className="switch">
                <legend>Rank banks</legend>
                {VIEWS.map(({ id, name }) => (
                  <label key={id}>
                    <input
                      type="radio"
                      name="order"
                      checked={view === id}
                      onChange={() => choose(id)}
                      onClick={() => setTouched(true)}
                    />
                    <span>{name}</span>
                  </label>
                ))}
              </fieldset>
            </div>
            <Radar
              rows={view === "cards" ? CARDS : view === "count" ? byCount : bySize}
              turned={TURNED[view]}
              sides={SIDES[view]}
              followed={company}
              onFollow={follow}
            />
            <div className="company" aria-live="polite">
              <h3>{company}</h3>
              <p>
                {view !== "cards"
                  ? `${ordinal(place(byCount, company))} by count, ${ordinal(place(bySize, company))} for its size, out of ${byCount.length}.`
                  : card < 0
                    ? "It has too few card complaints or card loans to be ranked this way."
                    : `${ordinal(card + 1)} of ${CARDS.length} for its card lending: ${CARDS[card]!.rate.toFixed(1)} card complaints per $1 billion owed on its cards.`}
              </p>
              <a href={companyLink(company)}>See its record</a>
            </div>
          </div>
        </div>
      </section>

      <Sorter />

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

      <section className="more">
        <p className="caution">
          Complaints from {month(summary.period_start)} to {month(summary.period_end)}. Card lenders
          such as Bread Financial hold few deposits for their number of customers, so they rank high
          by deposits. Ranking by cards is fairer to them, and counts only credit card complaints.
        </p>
        <FullList summary={summary} order={order} followed={company} onFollow={follow} />
      </section>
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
      <summary>Show the full ranking</summary>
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
