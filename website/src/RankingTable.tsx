import { useLayoutEffect, useRef } from "react";
import { change, rate, whole, type Order, type Ranking } from "./data";

interface Props {
  rows: Ranking[];
  order: Order;
  rateUnit: string;
  /** Share of complaints closed with a fix, by company. */
  fixes: Map<string, number>;
  followed: string;
  onFollow: (company: string) => void;
}

export function RankingTable({ rows, order, rateUnit, fixes, followed, onFollow }: Props) {
  const body = useRef<HTMLTableSectionElement>(null);
  const positions = useRef(new Map<string, number>());

  // When the order changes, each row slides from its old place to its new one.
  useLayoutEffect(() => {
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const next = new Map<string, number>();
    for (const row of body.current?.rows ?? []) {
      const company = row.dataset.company!;
      const before = positions.current.get(company);
      next.set(company, row.offsetTop);
      if (!still && before !== undefined && before !== row.offsetTop) {
        row.animate?.(
          [{ transform: `translateY(${before - row.offsetTop}px)` }, { transform: "none" }],
          { duration: 700, easing: "cubic-bezier(0.22, 1, 0.36, 1)" },
        );
      }
    }
    positions.current = next;
  }, [rows]);

  const value = (row: Ranking) => (order === "count" ? row.complaints : row.complaint_rate);
  const longest = Math.max(...rows.map(value));

  return (
    <table className="ranking">
      <thead>
        <tr>
          <th scope="col" className="place">
            Rank
          </th>
          <th scope="col">Company</th>
          <th scope="col" className="amount">
            {order === "count" ? "Complaints" : `Complaints ${rateUnit}`}
          </th>
          <th scope="col" className="change">
            {order === "count" ? "Count" : "Rate"} vs. year before
          </th>
          <th scope="col" className="fixes">
            Fixed
          </th>
        </tr>
      </thead>
      <tbody ref={body}>
        {rows.map((row, index) => (
          <tr
            key={row.company}
            data-company={row.company}
            className={row.company === followed ? "followed" : undefined}
            onClick={() => onFollow(row.company)}
          >
            <td className="place">{index + 1}</td>
            <th scope="row">
              <button type="button" aria-pressed={row.company === followed}>
                {row.company}
              </button>
            </th>
            <td className="amount">
              <div className="measure">
                <span className="bar" style={{ width: `${(value(row) / longest) * 100}%` }} />
                <span className="value">
                  {order === "count" ? whole(row.complaints) : rate(row.complaint_rate)}
                </span>
              </div>
            </td>
            <td className="change">
              {change(
                order === "count"
                  ? row.prior_complaints
                    ? (row.complaints / row.prior_complaints - 1) * 100
                    : null
                  : row.rate_change_pct,
              )}
            </td>
            <td className="fixes">{fixes.get(row.company)?.toFixed(0) ?? "0"}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
