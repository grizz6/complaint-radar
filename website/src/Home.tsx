import { useEffect, useMemo, useState } from "react";
import dashboard from "./dashboard.json";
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
import fixesChart from "./posters/what-goes-wrong-chart.webp";
import monthsChart from "./posters/getting-worse-chart.webp";
import statesChart from "./posters/where-chart.webp";
import { Radar } from "./Radar";
import { RankingTable } from "./RankingTable";
import { companyLink, dashboardLink } from "./routes";

export function Home({ summary }: { summary: Summary }) {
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
        <div className="controls">
          <h1>The biggest pile is not the biggest problem</h1>
          <p className="opening">
            Big banks collect more complaints because they have more customers. Count for size, and
            different names move to the center.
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
            Closer to the center means a higher place: the rings mark the top 5, 10 and 15. Bigger
            dots have more complaints. Direction means nothing. Select a dot to follow it.
          </figcaption>
        </figure>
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

      <Story summary={summary} />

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

/** Each chapter makes one point, then opens the dashboard page that shows it in full. */
function Story({ summary }: { summary: Summary }) {
  const found = findings(summary);
  const where = dashboard.pages.find((page) => page.slug === "where")!;
  const chapters = [
    {
      slug: "getting-worse",
      ...found.find((f) => f.about === "change"),
      picture: monthsChart,
      size: [1144, 614],
      alt: "A grid of every company by month since 2022. Squares darken toward 2026, which means more complaints than that company's average.",
      link: "See every company month by month",
    },
    {
      slug: "what-goes-wrong",
      ...found.find((f) => f.about === "replies"),
      picture: fixesChart,
      size: [1144, 794],
      alt: "A grid showing what share of each company's complaints is about each product, beside bars showing how often complaints end with money or another fix.",
      link: "See what people report, and who fixes it",
    },
    {
      slug: "where",
      title: where.headline,
      text: where.lead,
      picture: statesChart,
      size: [1144, 644],
      alt: "A map where every state is a square of the same size. Georgia, South Carolina, Mississippi, Florida and Texas are among the darkest.",
      link: "Explore the states",
    },
  ];
  return (
    <section className="story" aria-label="What the complaints show">
      {chapters
        .filter((chapter) => chapter.title)
        .map((chapter) => (
          <article key={chapter.slug}>
            <div>
              <h2>{chapter.title}</h2>
              <p>{chapter.text}</p>
              <a className="action" href={dashboardLink(chapter.slug)}>
                {chapter.link}
              </a>
            </div>
            <a className="picture" href={dashboardLink(chapter.slug)} tabIndex={-1}>
              <img
                src={chapter.picture}
                alt={chapter.alt}
                width={chapter.size[0]}
                height={chapter.size[1]}
                loading="lazy"
              />
            </a>
          </article>
        ))}
    </section>
  );
}
