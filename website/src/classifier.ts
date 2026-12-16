const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
export const MAX_CHARACTERS = 5000;

export interface Guess {
  product: string;
  chance: number;
  clues: string[];
  /** How often the model was right on the main test when it was this sure (docs/classifier.md). */
  right: number;
  /** The three likeliest products, best first. */
  top: { product: string; chance: number }[];
}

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

/** The server sleeps when nobody uses it. This starts it while someone is still writing. */
export function wake(): void {
  fetch(`${API}/health`).catch(() => {});
}

/** Sends a complaint to the classifier. Throws an error a visitor can read. */
export async function findProduct(text: string): Promise<Guess> {
  let response: Response;
  try {
    response = await fetch(`${API}/classify`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      signal: AbortSignal.timeout(90_000),
    });
  } catch {
    throw new Error("The classifier did not answer. Wait a minute, then try again.");
  }
  const body = await response.json();
  if (!response.ok)
    throw new Error(typeof body.detail === "string" ? body.detail : "Shorten the text.");
  const top = (body.guesses as Guess["top"])
    .slice(0, 3)
    .map(({ product, chance }) => ({ product: SHORT_NAMES[product] ?? product, chance }));
  const [first] = top;
  if (!first) throw new Error("The classifier had no answer for this text.");
  return {
    product: first.product,
    chance: first.chance,
    clues: body.clues,
    right: TESTED.find((band) => first.chance >= band.sure)!.right,
    top,
  };
}
