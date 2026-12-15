import { useState } from "react";
import type { Field, Point } from "./standing";

const WIDE = 760;
const TALL = 520;
// Room for one name above another, at the larger size phones use.
const LINE = 27;
const EDGE = { top: 34, right: 24, bottom: 46, left: 24 };

interface Props {
  field: Field;
  followed: string;
  onFollow: (company: string) => void;
}

/**
 * Getting worse runs to the right, giving money back runs up. The lines are the middle company,
 * so the bottom right corner holds those that rise faster and fix less than most. The full list
 * holds the same numbers for readers who do not see the chart.
 */
export function Quadrant({ field, followed, onFollow }: Props) {
  const [near, setNear] = useState<string | null>(null);
  const { points, middleChange, middleFixes, worry } = field;
  const most = Math.max(...points.map((p) => p.complaints));
  const [left, right] = reach(points.map((p) => p.change));
  const [low, high] = reach(points.map((p) => p.fixes));
  const x = (n: number) =>
    EDGE.left + ((n - left) / (right - left)) * (WIDE - EDGE.left - EDGE.right);
  const y = (n: number) =>
    TALL - EDGE.bottom - ((n - low) / (high - low)) * (TALL - EDGE.top - EDGE.bottom);
  const named = (p: Point) => worry.includes(p) || p.company === followed || p.company === near;
  const size = (p: Point) => 6 + 18 * Math.sqrt(p.complaints / most);
  const places = apart(
    points.filter(named).map((p) => {
      // Names point away from the dividing line, unless they would leave the chart.
      const left = x(p.change) < x(middleChange) ? x(p.change) > 190 : x(p.change) > WIDE * 0.8;
      return { company: p.company, left, y: y(p.fixes) + 5 };
    }),
  );
  const last = (p: Point) => Number(p.company === followed) + Number(p.company === near);

  return (
    <svg className="quadrant" viewBox={`0 0 ${WIDE} ${TALL}`} aria-hidden="true">
      <rect
        className="worry"
        x={x(middleChange)}
        y={y(middleFixes)}
        width={WIDE - EDGE.right - x(middleChange)}
        height={TALL - EDGE.bottom - y(middleFixes)}
      />
      <line x1={x(middleChange)} x2={x(middleChange)} y1={EDGE.top} y2={TALL - EDGE.bottom} />
      <line x1={EDGE.left} x2={WIDE - EDGE.right} y1={y(middleFixes)} y2={y(middleFixes)} />
      <text className="corner" x={EDGE.left} y={22}>
        Fixes more
      </text>
      <text className="corner end" x={WIDE - EDGE.right} y={TALL - 12}>
        Getting worse
      </text>
      {points
        .toSorted((a, b) => last(a) - last(b) || b.complaints - a.complaints)
        .map((p) => {
          const name = places.find((n) => n.company === p.company);
          return (
            <g
              key={p.company}
              className={`dot${worry.includes(p) ? " bad" : ""}${p.company === followed ? " followed" : ""}`}
              onClick={() => onFollow(p.company)}
              onPointerEnter={() => setNear(p.company)}
              onPointerLeave={() => setNear(null)}
            >
              <title>{`${p.company}: rate ${signed(p.change)} in a year, ${p.fixes.toFixed(0)}% fixed`}</title>
              <circle className="reach" cx={x(p.change)} cy={y(p.fixes)} r={Math.max(size(p), 18)} />
              <circle cx={x(p.change)} cy={y(p.fixes)} r={size(p)} />
              {name && (
                <text
                  className={name.left ? "end" : undefined}
                  x={x(p.change) + (name.left ? -size(p) - 7 : size(p) + 7)}
                  y={name.y}
                >
                  {p.company}
                </text>
              )}
            </g>
          );
        })}
    </svg>
  );
}

interface Name {
  company: string;
  left: boolean;
  y: number;
}

/** Moves names on the same side down until none touch. */
function apart(names: Name[]): Name[] {
  const placed: Name[] = [];
  for (const name of names.toSorted((a, b) => a.y - b.y)) {
    const above = placed.findLast((other) => other.left === name.left);
    placed.push(above && name.y - above.y < LINE ? { ...name, y: above.y + LINE } : name);
  }
  return placed;
}

export const signed = (n: number) => `${n > 0 ? "up" : "down"} ${Math.abs(Math.round(n))}%`;

/** A little room beyond the first and last dot. */
function reach(values: number[]): [number, number] {
  const [from, to] = [Math.min(...values), Math.max(...values)];
  const room = (to - from || 1) * 0.07;
  return [from - room, to + room];
}
