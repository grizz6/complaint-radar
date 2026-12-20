import type { CSSProperties } from "react";
import bearings from "./bearings.json";
import { ordinal } from "./data";

const RADIUS = 440;

/** Where a name goes on a phone, where the usual place below its dot would cover a neighbor. */
export type Side = "above" | "left" | "right";
const RINGS = [5, 10, 15];

interface Props {
  rows: { company: string; complaints: number }[];
  /** Degrees to turn a company whose name would otherwise cover another. */
  turned?: Record<string, number>;
  /** On a phone, names are larger: these companies show theirs beside or above the dot. */
  sides?: Record<string, Side>;
  followed: string;
  onFollow: (company: string) => void;
}

/**
 * Each company keeps one direction. Only its distance changes: the closer to the center, the
 * higher its place. Screen readers and keyboards use the list below, which holds the same facts.
 */
export function Radar({ rows, turned = {}, sides = {}, followed, onFollow }: Props) {
  const most = Math.max(...rows.map((row) => row.complaints));
  const blips = rows
    .map((row, index) => {
      const place = index + 1;
      const { x, y } = position(row.company, index, rows.length, turned[row.company]);
      const band = place <= 5 ? "near" : place <= 10 ? "middle" : "far";
      return {
        row,
        place,
        size: 9 + 35 * Math.sqrt(row.complaints / most),
        look: `${band}${row.company === followed ? " followed" : ""}`,
        style: { transform: `translate(${x}px, ${y}px)` },
      };
    })
    .sort((a, b) => a.row.company.localeCompare(b.row.company));
  return (
    <svg className="radar" viewBox="-500 -500 1000 1000" aria-hidden="true">
      <circle className="disc" r={RADIUS} />
      {RINGS.filter((ring) => ring < rows.length).map((ring) => (
        <circle key={ring} className="ring" r={distance(ring, rows.length)} />
      ))}
      <circle className="core" r={7} />
      {blips.map(({ row, place, size, look, style }) => (
        <g
          key={row.company}
          className={`blip ${look}`}
          data-company={row.company}
          style={style}
          onClick={() => onFollow(row.company)}
        >
          <title>{`${row.company}: ${ordinal(place)} of ${rows.length}`}</title>
          <circle className="reach" r={Math.max(size, 30)} />
          <circle className="halo" r={size + 14} />
          <circle className="dot" r={size} />
        </g>
      ))}
      {/* Names come last, so no dot can cover one. */}
      {blips.map(({ row, size, look, style }) => (
        <g
          key={row.company}
          className={`blip name ${look}`}
          data-side={sides[row.company]}
          style={{ ...style, "--size": `${size}px` } as CSSProperties}
        >
          <text y={size + 25}>{row.company.replace(/ \(.*\)$/, "")}</text>
        </g>
      ))}
    </svg>
  );
}

/** The square root spreads the companies evenly over the disc instead of crowding the center. */
function distance(place: number, companies: number): number {
  return RADIUS * Math.sqrt(place / companies);
}

function position(company: string, index: number, companies: number, extra = 0) {
  const known = (bearings as Record<string, number>)[company];
  // A company added to the data later gets a steady direction from its place in the list.
  const angle = ((known ?? index * 137.5) + extra) * (Math.PI / 180);
  const far = distance(index + 0.5, companies);
  return { x: Math.round(far * Math.cos(angle)), y: Math.round(-far * Math.sin(angle)) };
}
