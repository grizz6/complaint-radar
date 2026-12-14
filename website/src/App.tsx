import { useEffect, useMemo, useState } from "react";
import {
  MEASURES,
  month,
  ordinal,
  place,
  ranked,
  rate,
  whole,
  type MeasureId,
  type Order,
  type Summary,
} from "./data";
import { findings } from "./findings";
import { RankingTable } from "./RankingTable";

const REPO = "https://github.com/grizz6/complaint-radar";
const DASHBOARD =
  "https://public.tableau.com/app/profile/grishma.gajurel2394/viz/ComplaintRadar_17972048001850/Companyranking";

export function App() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetch(`${import.meta.env.BASE_URL}data/summary.json`)
      .then((response) => {
        if (!response.ok) throw new Error(`summary.json: ${response.status}`);
        return response.json();
      })
      .then(setSummary)
      .catch(() => setFailed(true));
  }, []);

  if (failed) {
    return (
      <main className="message">
        <h1>The complaint data did not load</h1>
        <p>Check your connection, then reload the page.</p>
      </main>
    );
  }
  return summary ? <Home summary={summary} /> : <main className="message">Loading the data</main>;
}

export function Home({ summary }: { summary: Summary }) {
  const [measureId, setMeasureId] = useState<MeasureId>("all_per_billion_deposits");
  const [order, setOrder] = useState<Order>("count");
  const [followed, setFollowed] = useState("JPMorgan Chase");

  const measure = MEASURES.find((m) => m.id === measureId)!;
  const byCount = useMemo(() => ranked(summary, measureId, "count"), [summary, measureId]);
  const bySize = useMemo(() => ranked(summary, measureId, "size"), [summary, measureId]);
  const unranked = summary.rankings.filter((r) => r.measure === measureId && r.rank === null);
  // A company without a rank on this measure cannot be followed, so the largest takes its place.
  const company = byCount.find((row) => row.company === followed) ?? byCount[0];

  return (
    <>
      <main>
        <section className="lead">
          <div className="controls">
            <p className="site">Complaint Radar</p>
            <h1>Which banks have a complaint problem for their size?</h1>
            <p>
              Big banks get more complaints because they have more customers. Switch the order to see
              who stands out once size is counted.
            </p>

            <fieldset className="switch">
              <legend>Order by</legend>
              <label>
                <input
                  type="radio"
                  name="order"
                  checked={order === "count"}
                  onChange={() => setOrder("count")}
                />
                <span>Complaint count</span>
              </label>
              <label>
                <input
                  type="radio"
                  name="order"
                  checked={order === "size"}
                  onChange={() => setOrder("size")}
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
                    onChange={() => setMeasureId(m.id)}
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
                  <p>One month holds a large share of its complaints, so read its change with care.</p>
                )}
              </div>
            )}
          </div>

          <div className="sheet">
            <p className="period">
              Complaints received {month(summary.period_start)} to {month(summary.period_end)}.
              Select a company to follow it.
            </p>
            <RankingTable
              rows={order === "count" ? byCount : bySize}
              order={order}
              rateUnit={measure.rateUnit}
              followed={company?.company ?? ""}
              onFollow={setFollowed}
            />
            <p className="caution">{measure.caution}</p>
            {unranked.length > 0 && (
              <details>
                <summary>
                  {unranked.length} {unranked.length === 1 ? "company is" : "companies are"} not ranked
                  here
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

        <section className="findings">
          <h2>What stands out</h2>
          <dl>
            {findings(summary).map((finding) => (
              <div key={finding.title}>
                <dt>{finding.title}</dt>
                <dd>{finding.text}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="reading">
          <h2>Before you judge a bank</h2>
          <p>
            A complaint is one customer's account. The Consumer Financial Protection Bureau (CFPB)
            publishes complaints without checking every fact, so a high rank is a reason to look
            closer, not proof of wrongdoing.
          </p>
          <p>
            Only large companies that could be matched to federal size records are included. Merged
            companies, such as Discover and Capital One, count as one.
          </p>
        </section>
      </main>

      <footer>
        <ul>
          <li>
            <a href={DASHBOARD}>Interactive dashboard on Tableau</a>
          </li>
          <li>
            <a href={`${REPO}/tree/main/docs`}>Reports and methods</a>
          </li>
          <li>
            <a href={REPO}>Code on GitHub</a>
          </li>
        </ul>
        <p>
          Built by Grishma Gajurel with public data from the CFPB, FDIC and HMDA. Not affiliated with
          any agency or company shown.
        </p>
      </footer>
    </>
  );
}
