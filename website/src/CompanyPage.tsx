import {
  change,
  companyNames,
  MEASURES,
  NO_SIZE,
  month,
  ordinal,
  place,
  ranked,
  rate,
  share,
  whole,
  type Companies,
  type Summary,
} from "./data";
import { MonthlyChart } from "./MonthlyChart";
import { companyLink, compareLink, slugOf } from "./routes";

interface Props {
  summary: Summary;
  companies: Companies;
  slug: string | null;
}

export function CompanyPage({ summary, companies, slug }: Props) {
  const names = companyNames(summary);
  const name = names.find((n) => slugOf(n) === slug);
  return (
    <main className="page">
      <label className="picker">
        <span>Company</span>
        <select
          value={name ?? ""}
          onChange={(event) => {
            location.hash = companyLink(event.target.value);
          }}
        >
          {!name && <option value="">Choose a company</option>}
          {names.map((n) => (
            <option key={n}>{n}</option>
          ))}
        </select>
      </label>
      {name ? (
        <Details name={name} summary={summary} companies={companies} />
      ) : (
        <>
          <h1>Look up a company</h1>
          <p>
            {slug
              ? "That company is not in the data. Choose one from the list above."
              : `See the complaint record of any of the ${names.length} banks and lenders covered here.`}
          </p>
        </>
      )}
    </main>
  );
}

function Details({ name, summary, companies }: Omit<Props, "slug"> & { name: string }) {
  const { history, products } = companies[name] ?? { history: [], products: [] };
  const reply = summary.responses.find((row) => row.company === name);
  const total = products.reduce((sum, row) => sum + row.complaints, 0);
  const jumps = history.filter((row) => row.is_jump).reverse();
  const period = `${month(summary.period_start)} to ${month(summary.period_end)}`;

  return (
    <>
      <h1>{name}</h1>
      <p className="intro">
        {whole(total)} complaints from {period}.{" "}
        <a href={compareLink([name])}>Compare with another company</a>
      </p>

      <section>
        <h2>For its size</h2>
        <dl className="measures-list">
          {MEASURES.map((measure) => {
            const row = summary.rankings.find(
              (r) => r.company === name && r.measure === measure.id,
            );
            const rows = ranked(summary, measure.id, "size");
            return (
              <div key={measure.id}>
                <dt>{measure.name}</dt>
                {row?.rank == null ? (
                  <dd>
                    <span className="figure">Not ranked</span>
                    <span>{row?.not_ranked_reason ?? NO_SIZE}</span>
                  </dd>
                ) : (
                  <dd>
                    <span className="figure">
                      {ordinal(place(rows, name))} of {rows.length}
                    </span>
                    <span>
                      {rate(row.complaint_rate)} {measure.rateUnit}. {change(row.rate_change_pct)}{" "}
                      from the year before.
                    </span>
                  </dd>
                )}
              </div>
            );
          })}
        </dl>
        <p className="note">
          1st means the most complaints for its size. The measures suit different businesses, so a
          company can rank high on one and low on another.
        </p>
      </section>

      <section>
        <h2>Month by month</h2>
        <p className="note">
          Complaints each month, without credit reporting.
          {jumps.length > 0 && (
            <>
              {" "}
              <span className="key" aria-hidden="true" /> marks an unusual jump: at least 1.5 times
              the expected number, and at least 50 more.
            </>
          )}
        </p>
        <MonthlyChart company={name} history={history} />
        {jumps.length > 0 ? (
          <details>
            <summary>
              {jumps.length} unusual {jumps.length === 1 ? "jump" : "jumps"} since{" "}
              {month(history[0]!.month)}
            </summary>
            <table className="plain">
              <thead>
                <tr>
                  <th scope="col">Month</th>
                  <th scope="col">Complaints</th>
                  <th scope="col">Expected</th>
                  <th scope="col">Rose most</th>
                  <th scope="col">Other companies that jumped</th>
                </tr>
              </thead>
              <tbody>
                {jumps.map((row) => (
                  <tr key={row.month}>
                    <th scope="row">{month(row.month)}</th>
                    <td>{whole(row.complaints)}</td>
                    <td>{whole(row.expected)}</td>
                    <td>{row.main_product}</td>
                    <td>{row.companies_jumping - 1}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="note">
              News coverage or a letter shared by many people can cause a jump, so it is not proof
              that something went wrong.
            </p>
          </details>
        ) : (
          <p className="note">No unusual jumps in this period.</p>
        )}
      </section>

      <section>
        <h2>What people complain about</h2>
        <Products products={products} total={total} />
      </section>

      {reply && (
        <section>
          <h2>How it responds</h2>
          <p>
            {name} answered {share(reply.on_time_pct)} of {whole(reply.closed_complaints)} closed
            complaints on time, and {reply.relief_pct.toFixed(0)}% ended with money or another
            remedy for the customer. The federal data does not say how many days a reply took.
          </p>
        </section>
      )}
    </>
  );
}

/** Products under 1% are added together, so the list stays short. */
function Products({ products, total }: { products: Companies[string]["products"]; total: number }) {
  const shown = products.filter((row) => row.complaints / total >= 0.01);
  const rest = total - shown.reduce((sum, row) => sum + row.complaints, 0);
  const rows = rest > 0 ? [...shown, { product: "Everything else", complaints: rest }] : shown;
  const longest = Math.max(...rows.map((row) => row.complaints));
  return (
    <table className="bars">
      <tbody>
        {rows.map((row) => (
          <tr key={row.product}>
            <th scope="row">{row.product}</th>
            <td>
              <div className="measure">
                <span className="bar" style={{ width: `${(row.complaints / longest) * 100}%` }} />
                <span className="value">{whole(row.complaints)}</span>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
