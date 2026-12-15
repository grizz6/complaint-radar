import { useEffect, useRef, useState, type FormEvent } from "react";
import { answer, type Answer, type Facts } from "./ask";
import { Bars } from "./Bars";
import { findProduct, MAX_CHARACTERS, type Guess } from "./classifier";
import { companyNames, type Companies, type Summary } from "./data";
import { slugOf, type Route } from "./routes";

// A long talk keeps its latest part, so the panel stays quick.
const MEMORY = 39;
let nextId = 0;

interface Turn {
  id: number;
  question: string;
  answer: Answer;
}

interface Props {
  route: Route;
  summary: Summary;
  companies: Companies;
}

/** Companies on the page, so "is it getting worse?" needs no name. */
function onPage(route: Route, summary: Summary): string[] {
  const slugs =
    route.page === "compare" ? route.slugs : route.page === "company" ? [route.slug] : [];
  return companyNames(summary).filter((name) => slugs.includes(slugOf(name)));
}

function suggestions(route: Route, names: string[]): string[] {
  if (names.length === 1)
    return [
      `Is ${names[0]} getting worse?`,
      `What do people complain about at ${names[0]}?`,
      `How often does ${names[0]} give money back?`,
    ];
  if (names.length > 1)
    return [`Compare ${names.join(" and ")}`, "Which of them gives money back more often?"];
  if (route.page === "dashboard") {
    const byPage: Record<string, string[]> = {
      "getting-worse": ["Who is rising fastest?", "What counts as an unusual jump?"],
      "what-goes-wrong": ["Who gives money back most often?", "What do people complain about?"],
      where: ["Which states complain the most?", "Where did complaints grow fastest?"],
    };
    const here = byPage[route.slug ?? ""];
    if (here) return [...here, "Can I trust these numbers?"];
  }
  if (route.page === "company" || route.page === "compare")
    return ["How is Chase doing?", "Compare Capital One and Citi", "Who is improving?"];
  return [
    "Who is highest for its size?",
    "How is the ranking worked out?",
    "Who gives money back most often?",
  ];
}

export function AskBox({ route, summary, companies }: Props) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [subject, setSubject] = useState<string[]>([]);
  const input = useRef<HTMLTextAreaElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const topic = useRef("");

  const names = onPage(route, summary);
  const ideas = suggestions(route, names);
  const here = `${route.page}/${names.join()}`;
  // Moving to another page changes what "it" means.
  useEffect(() => setSubject([]), [here]);

  useEffect(() => {
    // Only the list moves, so the newest question sits at its top and the page stays still.
    const newest = list.current?.lastElementChild as HTMLElement | null;
    if (list.current && newest) list.current.scrollTop = newest.offsetTop - 12;
  }, [turns, open]);

  function ask(question: string) {
    const trimmed = question.trim();
    if (!trimmed) return;
    const facts: Facts = {
      summary,
      companies, about: subject.length > 0 ? subject : names,
      before: topic.current,
    };
    const reply = answer(trimmed, facts);
    const named = companyNames(summary).filter((name) =>
      reply.links?.some((link) => link.href.split("/").includes(slugOf(name))),
    );
    if (named.length > 0) setSubject(named);
    topic.current = reply.topic ?? "";
    setTurns((before) => [...before.slice(-MEMORY), { id: nextId++, question: trimmed, answer: reply }]);
    setText("");
    setOpen(true);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    ask(text);
  }

  function close() {
    setOpen(false);
    opener.current?.focus();
  }

  return (
    <>
      <section className="ask-strip" aria-labelledby="ask-title">
        <div>
          <h2 id="ask-title">Ask about these numbers</h2>
          <p>Name a bank, a state or a product. You can also paste a complaint.</p>
        </div>
        <div className="ideas">
          {ideas.map((idea) => (
            <button key={idea} type="button" onClick={() => ask(idea)}>
              {idea}
            </button>
          ))}
        </div>
      </section>

      <button
        ref={opener}
        type="button"
        className="ask-open"
        hidden={open}
        onClick={() => {
          setOpen(true);
          setTimeout(() => input.current?.focus());
        }}
      >
        Ask a question
      </button>

      {open && (
        <div
          className="ask-panel"
          role="dialog"
          aria-label="Ask a question"
          onKeyDown={(event) => event.key === "Escape" && close()}
        >
          <header>
            <h2>Ask a question</h2>
            <button type="button" onClick={close}>
              Close
            </button>
          </header>
          <ol
            className="turns"
            aria-live="polite"
            ref={list}
            onClick={(event) => {
              // On a phone the panel covers the page a link leads to, so it steps aside.
              const link = (event.target as HTMLElement).closest("a");
              if (link && window.matchMedia?.("(max-width: 36rem)").matches) setOpen(false);
            }}
          >
            {turns.length === 0 && (
              <li>
                <p>Answers come only from the numbers on this site. Try one of these:</p>
                <Ideas ideas={ideas} onAsk={ask} />
              </li>
            )}
            {turns.map((turn, i) => (
              <li key={turn.id}>
                <p className="question">{turn.question}</p>
                <Reply turn={turn} onAsk={ask} latest={i === turns.length - 1} />
              </li>
            ))}
          </ol>
          <form onSubmit={submit}>
            <label className="unseen" htmlFor="question">
              Your question
            </label>
            <textarea
              id="question"
              ref={input}
              rows={2}
              maxLength={MAX_CHARACTERS}
              placeholder="Is Wells Fargo getting worse?"
              value={text}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                // Enter also confirms a word in some languages' keyboards. That is not a question yet.
                if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
                event.preventDefault();
                ask(text);
              }}
            />
            <button type="submit" className="action" disabled={!text.trim()}>
              Ask
            </button>
          </form>
        </div>
      )}
    </>
  );
}

function Ideas({ ideas, onAsk }: { ideas: string[]; onAsk: (question: string) => void }) {
  return (
    <div className="ideas">
      {ideas.map((idea) => (
        <button key={idea} type="button" onClick={() => onAsk(idea)}>
          {idea}
        </button>
      ))}
    </div>
  );
}

function Reply({
  turn,
  latest,
  onAsk,
}: {
  turn: Turn;
  latest: boolean;
  onAsk: (question: string) => void;
}) {
  const { text, rows, links, next, complaint } = turn.answer;
  return (
    <>
      <p>{text}</p>
      {rows && rows.length > 0 && <Bars rows={rows} caption={text} />}
      {complaint && <FindProduct text={turn.question} />}
      {links && links.length > 0 && (
        <p className="links">
          {links.map((link) => (
            <a key={link.href} href={link.href}>
              {link.label}
            </a>
          ))}
        </p>
      )}
      {latest && next && <Ideas ideas={next} onAsk={onAsk} />}
    </>
  );
}

type Search =
  | { step: "ready" }
  | { step: "asking"; slow: boolean }
  | { step: "failed"; message: string }
  | { step: "done"; guess: Guess };

/** Nothing is sent until the visitor presses the button. */
function FindProduct({ text }: { text: string }) {
  const [search, setSearch] = useState<Search>({ step: "ready" });

  async function send() {
    setSearch({ step: "asking", slow: false });
    const slow = setTimeout(() => setSearch({ step: "asking", slow: true }), 3000);
    try {
      setSearch({ step: "done", guess: await findProduct(text) });
    } catch (error) {
      setSearch({ step: "failed", message: (error as Error).message });
    } finally {
      clearTimeout(slow);
    }
  }

  if (search.step === "done") {
    const { product, chance, right, clues } = search.guess;
    const sure = chance > 0.99 ? "over 99%" : `${Math.round(chance * 100)}%`;
    return (
      <div className="guess">
        <strong>{product}</strong>
        <p>
          The model is {sure} sure. In testing, it was right about {right}% of the time when it was
          this sure{chance < 0.5 ? ", so a person should decide" : ""}.
        </p>
        {clues.length > 0 && <p>Strongest clues: {clues.join(", ")}.</p>}
      </div>
    );
  }
  return (
    <>
      {search.step === "failed" && <p className="problem">{search.message}</p>}
      {search.step === "asking" ? (
        <p>
          {search.slow
            ? "Waking up the server, which sleeps when nobody is using it. This can take a minute."
            : "Reading the complaint"}
        </p>
      ) : (
        <>
          <button type="button" className="action" onClick={send}>
            Find its product
          </button>
          <p className="note">
            This sends the text to our classifier to be read. It is not saved. Leave out names and
            account numbers.
          </p>
        </>
      )}
    </>
  );
}
