import { useMemo, useState } from "react";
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
import { companyLink } from "./routes";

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
    <main>
      <section className="lead">
        <div className="controls">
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

        <div className="sheet">
          <p className="period">
            Complaints received {month(summary.period_start)} to {month(summary.period_end)}. Select
            a company to follow it.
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
  );
}
