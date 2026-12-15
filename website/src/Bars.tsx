export interface Bar {
  name: string;
  value: number;
  label: string;
  tone?: "bad";
  href?: string;
}

/** Horizontal bars with the number beside each one. Values below zero grow to the left. */
export function Bars({
  rows,
  caption,
  most = 0,
}: {
  rows: Bar[];
  caption: string;
  /** The longest bar's value, when two lists share one scale. */
  most?: number;
}) {
  const high = Math.max(most, ...rows.map((row) => row.value));
  const low = Math.min(0, ...rows.map((row) => row.value));
  const span = high - low || 1;
  return (
    <table className="bar-list">
      <caption className="unseen">{caption}</caption>
      <tbody>
        {rows.map((row) => (
          <tr key={row.name}>
            <th scope="row">{row.href ? <a href={row.href}>{row.name}</a> : row.name}</th>
            <td className="track">
              <span
                className={`bar ${row.tone ?? ""}`}
                style={{
                  marginLeft: `${((Math.min(row.value, 0) - low) / span) * 100}%`,
                  width: `${(Math.abs(row.value) / span) * 100}%`,
                }}
              />
            </td>
            <td className="value">{row.label}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
