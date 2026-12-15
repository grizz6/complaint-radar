import {
  companyNames,
  MEASURES,
  NO_SIZE,
  ordinal,
  place,
  ranked,
  rate,
  share,
  type Companies,
  type Summary,
} from "./data";
import { MonthlyChart } from "./MonthlyChart";
import { companyLink, compareLink, slugOf } from "./routes";

interface Props {
  summary: Summary;
  companies: Companies;
  slugs: string[];
}

const EXAMPLE = ["JPMorgan Chase", "Capital One"];

export function ComparePage({ summary, companies, slugs }: Props) {
  const names = companyNames(summary);
  // An address can name a company twice. It is still compared once.
  const asked = [...new Set(slugs)].flatMap((slug) => names.find((n) => slugOf(n) === slug) ?? []);
  const chosen = asked.length > 0 ? asked : EXAMPLE.filter((n) => names.includes(n));

  function choose(position: number, name: string) {
    const next = [...chosen];
    if (name) next[position] = name;
    else next.splice(position, 1);
    location.hash = compareLink(next);
  }

  // One more box than there are companies, up to three.
  const boxes = Math.min(chosen.length + 1, 3);

  return (
    <main className="page">
      <h1>Compare companies</h1>
      <div className="pickers">
        {Array.from({ length: boxes }, (_, i) => (
          <label className="picker" key={i}>
            <span>{["First", "Second", "Third"][i]} company</span>
            <select value={chosen[i] ?? ""} onChange={(event) => choose(i, event.target.value)}>
              {(i > 0 || !chosen[i]) && (
                <option value="">{chosen[i] ? "Remove" : "Add a company"}</option>
              )}
              {names
                .filter((n) => n === chosen[i] || !chosen.includes(n))
                .map((n) => (
                  <option key={n}>{n}</option>
                ))}
            </select>
          </label>
        ))}
      </div>

      <section>
        <h2>For their size</h2>
        {MEASURES.map((measure) => {
          const order = ranked(summary, measure.id, "size");
          const rows = chosen.map((name) => ({
            name,
            row: summary.rankings.find((r) => r.company === name && r.measure === measure.id),
          }));
          const longest = Math.max(
            ...rows.map(({ row }) => (row?.rank != null ? row.complaint_rate : 0)),
          );
          return (
            <table className="bars" key={measure.id}>
              <caption>
                <strong>{measure.name}</strong> {measure.rateUnit}
              </caption>
              <tbody>
                {rows.map(({ name, row }) => (
                  <tr key={name}>
                    <th scope="row">{name}</th>
                    {row?.rank != null ? (
                      <>
                        <td>
                          <div className="measure">
                            <span
                              className="bar"
                              style={{ width: `${(row.complaint_rate / longest) * 100}%` }}
                            />
                            <span className="value">{rate(row.complaint_rate)}</span>
                          </div>
                        </td>
                        <td className="rank">
                          {ordinal(place(order, name))} of {order.length}
                        </td>
                      </>
                    ) : (
                      <td colSpan={2} className="missing">
                        Not ranked: {row?.not_ranked_reason ?? NO_SIZE}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          );
        })}
      </section>

      <section>
        <h2>Replies</h2>
        <table className="plain replies">
          <thead>
            <tr>
              <th scope="col">Company</th>
              <th scope="col">On time</th>
              <th scope="col">Ended with a remedy</th>
            </tr>
          </thead>
          <tbody>
            {chosen.map((name) => {
              const reply = summary.responses.find((r) => r.company === name);
              return (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td>{reply ? share(reply.on_time_pct) : "No data"}</td>
                  <td>{reply ? `${reply.relief_pct.toFixed(0)}%` : "No data"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Month by month</h2>
        <p className="note">
          Each chart has its own scale, so compare the shapes, not the heights. Credit reporting is
          left out. <span className="key" aria-hidden="true" /> marks an unusual jump.
        </p>
        {chosen.map((name) => (
          <div className="panel" key={name}>
            <h3>
              <a href={companyLink(name)}>{name}</a>
            </h3>
            <MonthlyChart company={name} history={companies[name]?.history ?? []} height={180} />
          </div>
        ))}
      </section>
    </main>
  );
}
