import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { month, shortMonth, whole, type MonthRow } from "./data";

const MARGIN = { top: 14, right: 12, bottom: 28, left: 52 };

/** Round steps of 1, 2 or 5, so the axis shows numbers people would choose themselves. */
export function ticks(highest: number): number[] {
  const rough = Math.max(highest, 4) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((n) => n * power).find((n) => n >= rough)!;
  const count = Math.ceil(highest / step);
  return Array.from({ length: Math.max(count, 1) + 1 }, (_, i) => i * step);
}

export function MonthlyChart({
  company,
  history,
  height = 260,
}: {
  company: string;
  history: MonthRow[];
  height?: number;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [active, setActive] = useState<number | null>(null);

  useLayoutEffect(() => {
    const element = frame.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const measure = () => setWidth(element.clientWidth || 640);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  if (history.length === 0) return <p>No monthly numbers for {company} yet.</p>;

  const steps = ticks(Math.max(...history.map((row) => row.complaints)));
  const top = steps.at(-1)!;
  const innerWidth = width - MARGIN.left - MARGIN.right;
  const innerHeight = height - MARGIN.top - MARGIN.bottom;
  const x = (i: number) => MARGIN.left + (i / Math.max(history.length - 1, 1)) * innerWidth;
  const y = (n: number) => MARGIN.top + innerHeight * (1 - n / top);
  const path = history.map((row, i) => `${i ? "L" : "M"}${x(i)},${y(row.complaints)}`).join("");
  const jumps = history.filter((row) => row.is_jump).length;
  const row = active === null ? null : history[active]!;

  function point(event: PointerEvent<SVGSVGElement>) {
    const left = event.currentTarget.getBoundingClientRect().left;
    const share = (event.clientX - left - MARGIN.left) / innerWidth;
    const index = Math.round(share * (history.length - 1));
    setActive(Math.min(Math.max(index, 0), history.length - 1));
  }

  function step(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    const from = active ?? (move > 0 ? -1 : history.length);
    setActive(Math.min(Math.max(from + move, 0), history.length - 1));
  }

  return (
    <div className="chart" ref={frame}>
      <svg
        width={width}
        height={height}
        role="img"
        tabIndex={0}
        aria-label={`${company}: complaints each month, ${month(history[0]!.month)} to ${month(history.at(-1)!.month)}, with ${jumps} unusual ${jumps === 1 ? "jump" : "jumps"}. Use the arrow keys to read each month.`}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setActive(null)}
        onKeyDown={step}
        onBlur={() => setActive(null)}
      >
        {steps.map((n) => (
          <g key={n}>
            <line className="grid" x1={MARGIN.left} x2={width - MARGIN.right} y1={y(n)} y2={y(n)} />
            <text className="tick" x={MARGIN.left - 8} y={y(n)} dy="0.32em" textAnchor="end">
              {whole(n)}
            </text>
          </g>
        ))}
        {history.map((r, i) =>
          r.month.slice(5, 7) === "01" ? (
            <text key={r.month} className="tick" x={x(i)} y={height - 8} textAnchor="middle">
              {r.month.slice(0, 4)}
            </text>
          ) : null,
        )}
        {row && (
          <line
            className="cross"
            x1={x(active!)}
            x2={x(active!)}
            y1={MARGIN.top}
            y2={MARGIN.top + innerHeight}
          />
        )}
        <path className="line" d={path} />
        {history.map((r, i) =>
          r.is_jump ? (
            <circle key={r.month} className="jump" cx={x(i)} cy={y(r.complaints)} r={5.5} />
          ) : null,
        )}
        {row && <circle className="dot" cx={x(active!)} cy={y(row.complaints)} r={4.5} />}
      </svg>
      {row && (
        <p
          className={x(active!) > width / 2 ? "tooltip left" : "tooltip"}
          style={{ left: x(active!) }}
          role="status"
        >
          <strong>{whole(row.complaints)}</strong> in {shortMonth(row.month)}
          <br />
          {row.is_jump ? "Unusual jump: " : ""}
          {whole(row.expected)} expected
        </p>
      )}
    </div>
  );
}
