import { useEffect, useState } from "react";
import { findCompanies } from "./ask";
import { Bars } from "./Bars";
import {
  companyNames,
  month,
  place,
  ranked,
  share,
  whole,
  type Companies,
  type Summary,
} from "./data";
import { MonthlyChart } from "./MonthlyChart";
import { companyLink, compareLink, radarLink, slugOf } from "./routes";
import { ownMeasure, scales, verdict } from "./standing";
import { Strip } from "./Strip";

interface Props {
  summary: Summary;
  companies: Companies;
  slug: string | null;
  onChoose?: (company: string) => void;
}

export function CompanyPage({ summary, companies, slug, onChoose }: Props) {
  const names = companyNames(summary);
  const name = names.find((n) => slugOf(n) === slug);
  useEffect(() => {
    if (name) onChoose?.(name);
  }, [name, onChoose]);
  if (name) return <Details name={name} summary={summary} companies={companies} />;
  return <Search names={names} companies={companies} unknown={slug !== null} />;
}

/** Type part of a name or a nickname. Enter opens the first match. */
function Search({
  names,
  companies,
  unknown,
}: {
  names: string[];
  companies: Companies;
  unknown: boolean;
}) {
  const [text, setText] = useState("");
  const typed = text.trim().toLowerCase();
  const nicknamed = typed ? findCompanies(` ${typed} `, names).found : [];
  const shown = names
    .filter((n) => !typed || n.toLowerCase().includes(typed) || nicknamed.includes(n))
    .sort((a, b) => starts(b, typed) - starts(a, typed));
  const most = Math.max(1, ...names.map((n) => total(companies, n)));
  return (
    <main className="page">
      <div className="block">
        <h1>Find your bank</h1>
        <p className="intro">
          {unknown
            ? "That company is not in the data. Try a name below."
            : "See how many complaints it gets for its size, whether that is rising, and how often people get something back."}
        </p>
        <form
          className="search"
          role="search"
          onSubmit={(event) => {
            event.preventDefault();
            if (shown[0]) location.hash = companyLink(shown[0]);
          }}
        >
          <label className="unseen" htmlFor="bank">
            Bank or lender
          </label>
          <input
            id="bank"
            type="search"
            autoComplete="off"
            placeholder="Try Chase or Synchrony"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </form>
      </div>
      <p className="note found" role="status">
        {typed ? `${shown.length} of ${names.length}` : names.length} banks and lenders, with their
        complaints in 12 months
      </p>
      {shown.length > 0 ? (
        <ul className="banks" aria-label="Banks, with complaints in 12 months">
          {shown.map((n) => (
            <li key={n}>
              <a href={companyLink(n)}>
                {n}
                <span>{whole(total(companies, n))}</span>
                <i style={{ width: `${(total(companies, n) / most) * 100}%` }} aria-hidden="true" />
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p>
          No bank here matches "{text.trim()}". The site covers {names.length} large ones.
        </p>
      )}
    </main>
  );
}

const starts = (name: string, typed: string) =>
  Number(typed !== "" && name.toLowerCase().startsWith(typed));

const total = (companies: Companies, name: string) =>
  (companies[name]?.products ?? []).reduce((sum, row) => sum + row.complaints, 0);

function Details({
  name,
  summary,
  companies,
}: Omit<Props, "slug" | "onChoose"> & { name: string }) {
  const { history, products } = companies[name] ?? { history: [], products: [] };
  const reply = summary.responses.find((row) => row.company === name);
  const sum = total(companies, name);
  const jumps = history.filter((row) => row.is_jump).reverse();
  const measure = ownMeasure(summary, name) ?? "all_per_billion_deposits";

  return (
    <main className="page" key={name}>
      <div className="block">
        <p className="crumbs">
          <a href="#/company">All banks</a>
          <a href={compareLink([name])}>Compare it</a>
          {place(ranked(summary, "all_per_billion_deposits", "size"), name) > 0 && (
            <a href={radarLink(name)}>See where it ranks</a>
          )}
        </p>
        <h1>{name}</h1>
        <p className="intro">{verdict(summary, name)}</p>
      </div>

      <section className="strips" aria-label={`${name} among the others`}>
        {scales(summary, measure, [name]).map((scale) => (
          <Strip key={scale.title} scale={scale} chosen={[name]} />
        ))}
      </section>

      <div className="pair">
        <section>
          <h2>Complaints over time</h2>
          <p className="note">
            {jumps.length > 0 ? (
              <>
                Complaints each month, without credit reporting.{" "}
                <span className="key" aria-hidden="true" /> marks an unusual jump: at least 1.5
                times the expected number, and at least 50 more.
              </>
            ) : (
              "Complaints each month, without credit reporting. No month was an unusual jump."
            )}
          </p>
          <MonthlyChart company={name} history={history} />
          {jumps.length > 0 && (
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
            </details>
          )}
        </section>

        <section>
          <h2>What people complain about</h2>
          <p className="note">
            {whole(sum)} complaints from {month(summary.period_start)} to{" "}
            {month(summary.period_end)}.
          </p>
          <div className="exhibit">
            <Bars rows={topProducts(products, sum)} caption="Complaints by product" />
          </div>
          {reply && (
            <p className="note">
              It answered {share(reply.on_time_pct)} of complaints on time. The federal data does
              not say how many days a reply took.
            </p>
          )}
        </section>
      </div>
    </main>
  );
}

/** The five largest, then the rest as one, so the list stays short and still adds up. */
function topProducts(products: Companies[string]["products"], sum: number) {
  const row = (name: string, value: number) => ({
    name,
    value,
    label: `${whole(value)} (${sum ? Math.round((value / sum) * 100) : 0}%)`,
  });
  const first = products.slice(0, 5).map((p) => row(p.product, p.complaints));
  const rest = products.slice(5).reduce((n, p) => n + p.complaints, 0);
  return rest > 0 ? [...first, row("Everything else", rest)] : first;
}
