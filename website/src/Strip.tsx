import type { Scale } from "./standing";
import { median } from "./standing";
import { companyLink } from "./routes";

/**
 * One measure as a line of dots, one per company, so a number is always seen among the rest.
 * The text above each line says the same thing for readers who do not see the dots.
 */
export function Strip({ scale, chosen }: { scale: Scale; chosen: string[] }) {
  const numbers = scale.values.map((v) => v.value);
  const bend = (n: number) => (scale.stretched ? Math.log10(Math.max(n, 0.01)) : n);
  const low = Math.min(...numbers.map(bend));
  const span = Math.max(...numbers.map(bend)) - low || 1;
  const at = (n: number) => `${((bend(n) - low) / span) * 100}%`;
  const middle = median(numbers);
  return (
    <div className="strip">
      <h3>{scale.title}</h3>
      {chosen.map((company, i) => {
        const found = scale.values.find((v) => v.company === company);
        return (
          <p key={company} className="strip-value">
            {chosen.length > 1 && (
              <span>
                <b aria-hidden="true">{i + 1}</b> {company}
              </span>
            )}
            <strong>{found ? scale.say(found.value) : scale.missing(company)}</strong>
          </p>
        );
      })}
      <p className="note">Middle bank: {scale.say(middle)}</p>
      <div className="strip-line" aria-hidden="true">
        <i className="strip-middle" style={{ left: at(middle) }} />
        {scale.values.map(({ company, value }) => {
          const index = chosen.indexOf(company);
          return (
            <a
              key={company}
              className={index < 0 ? undefined : "chosen"}
              href={companyLink(company)}
              style={{ left: at(value) }}
              title={`${company}: ${scale.say(value)}`}
              tabIndex={-1}
            >
              {index >= 0 && chosen.length > 1 && <b>{index + 1}</b>}
            </a>
          );
        })}
      </div>
      <p className="strip-ends" aria-hidden="true">
        <span>{scale.low}</span>
        <span>{scale.high}</span>
      </p>
    </div>
  );
}
