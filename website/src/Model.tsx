import { useState, type ReactNode } from "react";
import { Bars } from "./Bars";
import { findProduct, MAX_CHARACTERS, wake, type Guess } from "./classifier";
import dashboard from "./dashboard.json";
import { dashboardLink } from "./routes";

type Search =
  | { step: "ready" }
  | { step: "asking"; slow: boolean }
  | { step: "failed"; message: string }
  | { step: "done"; guess: Guess; text: string };

/** Sends one text to the model and keeps track of the answer. */
export function useModel() {
  const [search, setSearch] = useState<Search>({ step: "ready" });
  async function send(text: string) {
    setSearch({ step: "asking", slow: false });
    const slow = setTimeout(() => setSearch({ step: "asking", slow: true }), 3000);
    try {
      setSearch({ step: "done", guess: await findProduct(text), text });
    } catch (error) {
      setSearch({ step: "failed", message: (error as Error).message });
    } finally {
      clearTimeout(slow);
    }
  }
  return { search, send, reset: () => setSearch({ step: "ready" }) };
}

export function Waiting({ slow }: { slow: boolean }) {
  return (
    <p className="waiting">
      {slow
        ? "Waking up the model, which sleeps when nobody is using it. This can take a minute."
        : "Reading the complaint"}
    </p>
  );
}

const percent = (chance: number) =>
  chance > 0.99 ? "over 99%" : chance < 0.01 ? "under 1%" : `${Math.round(chance * 100)}%`;

/** The model's answer, why it thinks so, and what usually happens to such complaints. */
export function Reading({ guess }: { guess: Guess }) {
  const { product, chance, right, top, clues } = guess;
  const usual = dashboard.outcomes.find((row) => row.product === product);
  return (
    <div className="guess">
      <strong>{product}</strong>
      <p>
        The model is {percent(chance)} sure. In testing, it was right about {right}% of the time
        when it was this sure{chance < 0.5 ? ", so a person should decide" : ""}.
      </p>
      <Bars
        rows={top.map((row) => ({
          name: row.product,
          value: row.chance,
          label: percent(row.chance),
        }))}
        caption="The three likeliest problems"
        most={1}
      />
      {clues.length > 0 && <p>Strongest clues: {clues.join(", ")}.</p>}
      {usual && (
        <p className="usual">
          Banks here closed <b>{usual.fixed.toFixed(0)}%</b> of complaints like this with money or
          another fix.
          {usual.best &&
            (usual.companies ?? 0) > 2 &&
            ` ${usual.best} did so most often, at ${usual.best_share?.toFixed(0)}%.`}{" "}
          <a href={dashboardLink("who-fixes-it")}>See every bank</a>
        </p>
      )}
    </div>
  );
}

/** Marks the words that decided the answer inside the text itself. */
export function Marked({ text, clues }: { text: string; clues: string[] }): ReactNode {
  const words = clues
    .map((clue) => clue.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+"))
    .sort((a, b) => b.length - a.length);
  if (words.length === 0) return text;
  return text
    .split(new RegExp(`(\\b(?:${words.join("|")})\\b)`, "gi"))
    .map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part));
}

const SAMPLES = [
  {
    name: "Charged twice",
    text: "I was charged twice for the same purchase on my credit card. I called three times, and the bank will not refund the second charge or explain why my dispute was closed.",
  },
  {
    name: "Locked account",
    text: "The bank closed my checking account without warning and is holding my direct deposit. I cannot pay my rent, and nobody can tell me when the money will be released.",
  },
  {
    name: "Debt I do not owe",
    text: "A collection agency keeps calling me about a debt that is not mine. I asked them in writing to validate the debt, and they only threatened to sue.",
  },
  {
    name: "Escrow jumped",
    text: "My mortgage payment went up by 400 dollars because the servicer made a mistake with my escrow account and paid the wrong property taxes.",
  },
];

const USUAL = dashboard.outcomes
  .toSorted((a, b) => b.fixed - a.fixed)
  .map((row) => ({ name: row.product, value: row.fixed, label: `${row.fixed.toFixed(0)}%` }));

/** The machine learning model as something to try, not something to read about. */
export function Sorter() {
  const [text, setText] = useState(SAMPLES[0]!.text);
  const { search, send, reset } = useModel();
  const write = (next: string) => {
    setText(next);
    if (search.step !== "asking") reset();
  };
  return (
    <section className="sorter" id="model" aria-labelledby="sorter-title">
      <div className="sorter-head">
        <h2 id="sorter-title">Describe a problem. The model works out what kind it is.</h2>
        <p>
          It learned from 225,016 real complaints, and named the right one of 11 problems for 81% of
          those it had never seen.
        </p>
      </div>
      <form
        className="sorter-form"
        onSubmit={(event) => {
          event.preventDefault();
          void send(text);
        }}
      >
        <div className="ideas" role="group" aria-label="Examples">
          {SAMPLES.map((sample) => (
            <button
              key={sample.name}
              type="button"
              aria-pressed={text === sample.text}
              onClick={() => {
                write(sample.text);
                wake();
              }}
            >
              {sample.name}
            </button>
          ))}
        </div>
        <label className="unseen" htmlFor="complaint">
          What went wrong
        </label>
        <textarea
          id="complaint"
          rows={7}
          maxLength={MAX_CHARACTERS}
          placeholder="Write what went wrong in your own words"
          value={text}
          onFocus={wake}
          onChange={(event) => write(event.target.value)}
        />
        <div className="sorter-send">
          <button
            type="submit"
            className="action"
            disabled={!text.trim() || search.step === "asking"}
          >
            Read it
          </button>
          <p className="note">
            The text is read by our model and not saved. Leave out names and account numbers.
          </p>
        </div>
      </form>
      <div className="sorter-answer" aria-live="polite">
        {search.step === "ready" && (
          <>
            <div>
              <h3>It matters which problem you have</h3>
              <p className="note">
                How often banks here closed each kind with money or another fix. The model tells you
                which one is yours.
              </p>
            </div>
            <Bars rows={USUAL} caption="Share of complaints fixed, by kind of problem" />
          </>
        )}
        {search.step === "asking" && <Waiting slow={search.slow} />}
        {search.step === "failed" && <p className="problem">{search.message}</p>}
        {search.step === "done" && (
          <>
            <Reading guess={search.guess} />
            <blockquote>
              <Marked text={search.text} clues={search.guess.clues} />
            </blockquote>
          </>
        )}
      </div>
    </section>
  );
}
