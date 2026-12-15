import { useState } from "react";
import dashboard from "./dashboard.json";
import { change, ordinal, whole } from "./data";

const STEPS = [80, 120, 170, 230, 290];

/** Every state is one square, so small states are as easy to see as large ones. */
export function StateMap() {
  const [code, setCode] = useState("GA");
  const at = dashboard.states.findIndex((state) => state.code === code);
  const state = dashboard.states[at]!;
  return (
    <div className="states">
      <p className="state-now" aria-live="polite">
        <strong>{state.name}</strong> {whole(state.rate)} per 100,000 people, {ordinal(at + 1)} of{" "}
        {dashboard.states.length}. {change(state.change)} from the year before.
      </p>
      <div className="tiles">
        {dashboard.states.map((s) => (
          <button
            key={s.code}
            type="button"
            className={`shade-${STEPS.filter((step) => s.rate >= step).length}`}
            style={{ gridColumn: s.col + 1, gridRow: s.row + 1 }}
            aria-pressed={s.code === code}
            aria-label={`${s.name}: ${whole(s.rate)}`}
            onClick={() => setCode(s.code)}
            onPointerEnter={() => setCode(s.code)}
          >
            {s.code}
            <span>{whole(s.rate)}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
