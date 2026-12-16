import { companyNames, MEASURES, place, ranked, type Companies, type Summary } from "./data";
import { MonthlyChart } from "./MonthlyChart";
import { companyLink, compareLink, slugOf } from "./routes";
import { scales } from "./standing";
import { Strip } from "./Strip";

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

  // The measure that ranks all of them, or the main one when none does.
  const measure =
    MEASURES.find(({ id }) => chosen.every((n) => place(ranked(summary, id, "size"), n) > 0))?.id ??
    "all_per_billion_deposits";

  // One more box than there are companies, up to three.
  const boxes = Math.min(chosen.length + 1, 3);

  return (
    <main className="page">
      <div className="block">
        <h1>Compare banks side by side</h1>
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
      </div>

      <section className="strips" aria-label="Side by side">
        {scales(summary, measure, chosen).map((scale) => (
          <Strip key={scale.title} scale={scale} chosen={chosen} />
        ))}
      </section>

      <section>
        <h2>Complaints over time</h2>
        <p className="note">
          Each chart has its own scale, so compare the shapes, not the heights. Credit reporting is
          left out. <span className="key" aria-hidden="true" /> marks an unusual jump.
        </p>
        <div className="panels">
          {chosen.map((name) => (
            <div className="panel" key={name}>
              <h3>
                <a href={companyLink(name)}>{name}</a>
              </h3>
              <MonthlyChart company={name} history={companies[name]?.history ?? []} height={200} />
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}
