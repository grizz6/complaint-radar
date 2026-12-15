import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { answer, type Answer, type Facts } from "./ask";
import { Bars } from "./Bars";
import { MAX_CHARACTERS } from "./classifier";
import { companyNames, type Companies, type Summary } from "./data";
import { Reading, useModel, Waiting } from "./Model";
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
  /** Nothing until the data has arrived. The page around the panel must not start over then. */
  data: { summary: Summary; companies: Companies } | null;
  children: ReactNode;
}

interface Asking {
  ask: (question: string) => void;
  open: () => void;
  ideas: string[];
}

const AskContext = createContext<Asking | null>(null);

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
      "who-fixes-it": ["Who gives money back most often?", "Who is rising fastest?"],
      "what-and-where": ["Which states complain the most?", "Where did complaints grow fastest?"],
    };
    const here = byPage[route.slug ?? ""];
    if (here) return [...here, "Can I trust these numbers?"];
  }
  if (route.page === "company" || route.page === "compare")
    return ["How is Chase doing?", "Compare Capital One and Citi", "Who is improving?"];
  return [
    "Who is highest for its size?",
    "Is Wells Fargo getting worse?",
    "Who gives money back most often?",
  ];
}

/** Holds the talk, so a question can be asked from anywhere on the page. */
export function AskBox({ route, data, children }: Props) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [subject, setSubject] = useState<string[]>([]);
  const input = useRef<HTMLTextAreaElement>(null);
  const opener = useRef<Element | null>(null);
  const list = useRef<HTMLOListElement>(null);
  const topic = useRef("");

  const names = data ? onPage(route, data.summary) : [];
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
    if (!trimmed || !data) return;
    const { summary } = data;
    const facts: Facts = {
      ...data,
      about: subject.length > 0 ? subject : names,
      before: topic.current,
    };
    const reply = answer(trimmed, facts);
    const named = companyNames(summary).filter((name) =>
      reply.links?.some((link) => link.href.split("/").includes(slugOf(name))),
    );
    if (named.length > 0) setSubject(named);
    topic.current = reply.topic ?? "";
    setTurns((before) => [
      ...before.slice(-MEMORY),
      { id: nextId++, question: trimmed, answer: reply },
    ]);
    setText("");
    show();
  }

  function show() {
    if (!open) opener.current = document.activeElement;
    setOpen(true);
    // On a phone the keyboard would cover the answer, so only a large screen starts in the box.
    if (window.matchMedia?.("(min-width: 48rem)").matches)
      setTimeout(() => input.current?.focus({ preventScroll: true }));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    ask(text);
  }

  function close() {
    setOpen(false);
    (opener.current as HTMLElement | null)?.focus?.();
  }

  return (
    <AskContext value={data && { ask, open: show, ideas }}>
      {children}

      {open && (
        <div
          className="ask-panel"
          role="dialog"
          aria-label="Ask the data"
          onKeyDown={(event) => event.key === "Escape" && close()}
        >
          <header>
            <h2>Ask the data</h2>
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
                <p>
                  Ask about a bank, a state or a kind of problem. Or describe what went wrong, and
                  the model will name the problem.
                </p>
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
              placeholder="Ask, or describe what went wrong"
              value={text}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                // Enter also confirms a word in some languages' keyboards. That is not a question yet.
                if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing)
                  return;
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
    </AskContext>
  );
}

/** The button in the top bar, within reach on every page. */
export function AskButton() {
  const asking = useContext(AskContext);
  return (
    <button type="button" className="ask-open" onClick={asking?.open} disabled={!asking}>
      Ask the data
    </button>
  );
}

/** A large box to ask in. The answer opens in the panel. */
export function AskBar({ title }: { title?: string }) {
  const asking = useContext(AskContext);
  const [text, setText] = useState("");
  if (!asking) return null;
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    asking!.ask(text);
    setText("");
  }
  return (
    <div className="ask-bar">
      {title && <h2>{title}</h2>}
      <form onSubmit={submit}>
        <label className="unseen" htmlFor="ask">
          Ask about a bank, or describe what went wrong
        </label>
        <input
          id="ask"
          type="text"
          autoComplete="off"
          maxLength={MAX_CHARACTERS}
          placeholder="Ask about a bank, or describe what went wrong"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" className="action">
          Ask
        </button>
      </form>
      <Ideas ideas={asking.ideas} onAsk={asking.ask} />
    </div>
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

/** Nothing is sent until the visitor presses the button. */
function FindProduct({ text }: { text: string }) {
  const { search, send } = useModel();
  if (search.step === "done") return <Reading guess={search.guess} />;
  return (
    <>
      {search.step === "failed" && <p className="problem">{search.message}</p>}
      {search.step === "asking" ? (
        <Waiting slow={search.slow} />
      ) : (
        <>
          <button type="button" className="action" onClick={() => void send(text)}>
            Name the problem
          </button>
          <p className="note">
            This sends the text to our model to be read. It is not saved. Leave out names and
            account numbers.
          </p>
        </>
      )}
    </>
  );
}
