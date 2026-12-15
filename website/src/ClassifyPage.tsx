import { useEffect, useRef, useState, type FormEvent } from "react";

const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const REPORT = "https://github.com/grizz6/complaint-radar/blob/main/docs/classifier.md";
const MAX_CHARACTERS = 5000;
const MIN_LETTERS = 30;

interface Answer {
  guesses: { product: string; chance: number }[];
  clues: string[];
}

type State =
  | { step: "idle" }
  | { step: "asking"; slow: boolean }
  | { step: "failed"; message: string }
  | { step: "done"; answer: Answer };

/** Made-up complaints, for visitors who only want to see how it works. */
const EXAMPLES = [
  {
    name: "A payment that went up",
    text: "My servicer raised my monthly payment because of an escrow shortage, but my property taxes did not change. They will not explain how they worked it out.",
  },
  {
    name: "A scam",
    text: "I sent $800 through Zelle to someone who turned out to be a scammer. My bank says it cannot get the money back.",
  },
  {
    name: "One that fits two products",
    text: "There is an account on my credit report that is not mine. The collection company will not prove that I owe it, and it is hurting my score.",
  },
];

/** How often the model was right on the main test, by how sure it was (docs/classifier.md). */
const TESTED = [
  { sure: 0.9, right: 95 },
  { sure: 0.7, right: 85 },
  { sure: 0.5, right: 65 },
  { sure: 0, right: 46 },
];

const SHORT_NAMES: Record<string, string> = {
  "Credit reporting or other personal consumer reports": "Credit reporting",
  "Money transfer, virtual currency, or money service": "Money transfer or virtual currency",
  "Payday loan, title loan, personal loan, or advance loan": "Payday, title or personal loan",
};

export function ClassifyPage() {
  const [text, setText] = useState("");
  const [state, setState] = useState<State>({ step: "idle" });
  const request = useRef<AbortController | null>(null);
  const letters = text.match(/\p{L}/gu)?.length ?? 0;

  useEffect(() => {
    // The free server sleeps when it is not used. Waking it now saves the visitor a wait later.
    fetch(`${API}/health`).catch(() => {});
    return () => request.current?.abort();
  }, []);

  async function ask(event: FormEvent) {
    event.preventDefault();
    if (letters < MIN_LETTERS) {
      setState({
        step: "failed",
        message: "Write at least a sentence, so there is enough to read.",
      });
      return;
    }
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setState({ step: "asking", slow: false });
    const slow = setTimeout(() => setState({ step: "asking", slow: true }), 3000);
    const stop = setTimeout(() => controller.abort("timeout"), 90_000);
    try {
      const response = await fetch(`${API}/classify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
        signal: controller.signal,
      });
      const body = await response.json();
      if (response.ok) setState({ step: "done", answer: body });
      else {
        const message = typeof body.detail === "string" ? body.detail : "Shorten the text.";
        setState({ step: "failed", message });
      }
    } catch {
      // A newer question, or leaving the page, also ends the request. That is not a failure.
      if (controller.signal.aborted && controller.signal.reason !== "timeout") return;
      setState({
        step: "failed",
        message: "The classifier did not answer. Wait a minute, then try again.",
      });
    } finally {
      clearTimeout(slow);
      clearTimeout(stop);
    }
  }

  return (
    <main className="page">
      <h1>Which product is this complaint about?</h1>
      <p className="intro">
        Type a complaint. A model that learned from 225,016 real ones picks the product it fits
        best, the way a bank could send each complaint to the right team.
      </p>

      <form onSubmit={ask}>
        <label htmlFor="complaint">Complaint</label>
        <textarea
          id="complaint"
          rows={6}
          maxLength={MAX_CHARACTERS}
          value={text}
          aria-describedby="privacy"
          onChange={(event) => {
            setText(event.target.value);
            setState({ step: "idle" });
            request.current?.abort();
          }}
        />
        <p className="note" id="privacy">
          Leave out names, account numbers and other personal details. The text is sent to the
          classifier to be read, and it is not saved.
        </p>
        <button type="submit" className="action" disabled={state.step === "asking"}>
          Find the product
        </button>
      </form>

      <div className="examples">
        <span>Or try an example:</span>
        {EXAMPLES.map((example) => (
          <button
            type="button"
            key={example.name}
            onClick={() => {
              request.current?.abort();
              setText(example.text);
              setState({ step: "idle" });
            }}
          >
            {example.name}
          </button>
        ))}
      </div>

      <div aria-live="polite">
        {state.step === "asking" && (
          <p className="waiting">
            {state.slow
              ? "Waking up the server, which sleeps when nobody is using it. This can take a minute."
              : "Reading the complaint"}
          </p>
        )}
        {state.step === "failed" && <p className="problem">{state.message}</p>}
        {state.step === "done" && <Result answer={state.answer} />}
      </div>

      <section>
        <h2>How it works</h2>
        <p>
          The model scores words and two-word phrases by how strongly they point to each of 11
          products, then adds up the evidence. On complaints it had never seen, it was right 81% of
          the time.
        </p>
        <p>
          Many of its mistakes are complaints that fit two products, such as a wrong debt on a
          credit report. It only reads English. <a href={REPORT}>Read the full report</a>
        </p>
      </section>
    </main>
  );
}

function Result({ answer }: { answer: Answer }) {
  const [first] = answer.guesses;
  if (!first) return null;
  const tested = TESTED.find((band) => first.chance >= band.sure)!;
  const shown = answer.guesses.slice(0, 3);
  return (
    <section className="result">
      <h2>{name(first.product)}</h2>
      <p>
        {first.chance < 0.5 ? "The model is not sure. " : ""}
        It is {percent(first.chance)} sure. In testing, it was right about {tested.right}% of the
        time when it was this sure
        {first.chance < 0.5 ? ", so a person should decide." : "."}
      </p>
      <table className="bars">
        <caption>Its three best matches</caption>
        <tbody>
          {shown.map((guess) => (
            <tr key={guess.product}>
              <th scope="row">{name(guess.product)}</th>
              <td>
                <div className="measure">
                  <span className="bar" style={{ width: `${guess.chance * 100}%` }} />
                  <span className="value">{percent(guess.chance)}</span>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {answer.clues.length > 0 && (
        <p>
          Strongest clues:{" "}
          {answer.clues.map((clue) => (
            <mark key={clue}>{clue}</mark>
          ))}
        </p>
      )}
    </section>
  );
}

const name = (product: string) => SHORT_NAMES[product] ?? product;

function percent(chance: number): string {
  if (chance > 0.99) return ">99%";
  return chance < 0.01 ? "<1%" : `${Math.round(chance * 100)}%`;
}
