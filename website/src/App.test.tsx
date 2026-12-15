import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";
import bearings from "./bearings.json";
import { ClassifyPage } from "./ClassifyPage";
import { CompanyPage } from "./CompanyPage";
import { ComparePage } from "./ComparePage";
import { DashboardPage } from "./DashboardPage";
import { change, ordinal, rate, share, type Companies, type Ranking, type Summary } from "./data";
import { findings } from "./findings";
import { Home } from "./Home";
import { ticks } from "./MonthlyChart";
import { compareLink, parseRoute, slugOf } from "./routes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function row(company: string, complaints: number, size: number, extra: Partial<Ranking> = {}) {
  return {
    company,
    measure: "all_per_billion_deposits",
    complaints,
    prior_complaints: complaints / 2,
    size_units: size,
    complaint_rate: complaints / size,
    rate_change_pct: 20,
    has_spike_month: false,
    rank: 1,
    not_ranked_reason: null,
    ...extra,
  } satisfies Ranking;
}

const summary: Summary = {
  period_start: "2025-11-01",
  period_end: "2026-10-31",
  rankings: [
    row("Giant Bank", 9000, 3000),
    row("Small Bank", 1000, 10, { rate_change_pct: 80 }),
    row("Steady Bank", 2000, 100, { rate_change_pct: -5 }),
    row("Odd Bank", 50, 1, { rank: null, not_ranked_reason: "Too few complaints" }),
  ],
  responses: [
    { company: "Giant Bank", closed_complaints: 9000, on_time_pct: 99.9, relief_pct: 20 },
    { company: "Small Bank", closed_complaints: 1000, on_time_pct: 95.5, relief_pct: 5 },
  ],
};

const month = (iso: string, complaints: number, is_jump = false) => ({
  month: iso,
  complaints,
  expected: 100,
  is_jump,
  main_product: is_jump ? "Mortgage" : null,
  companies_jumping: is_jump ? 3 : 0,
});

const companies: Companies = {
  "Giant Bank": {
    history: [month("2026-01-01", 110), month("2026-02-01", 400, true), month("2026-03-01", 120)],
    products: [
      { product: "Mortgage", complaints: 8950 },
      { product: "Credit card", complaints: 30 },
      { product: "Student loan", complaints: 20 },
    ],
  },
};

function order(): (string | null)[] {
  const [, body] = within(screen.getByRole("table")).getAllByRole("rowgroup");
  return within(body!)
    .getAllByRole("button")
    .map((button) => button.textContent);
}

test("switching to size rearranges the ranking", () => {
  render(<Home summary={summary} />);
  expect(order()).toEqual(["Giant Bank", "Steady Bank", "Small Bank"]);
  fireEvent.click(screen.getByLabelText("For its size"));
  expect(order()).toEqual(["Small Bank", "Steady Bank", "Giant Bank"]);
});

test("on the radar, a higher place is closer to the center", () => {
  const { container } = render(<Home summary={summary} />);
  const far = (name: string) => {
    const blip = container.querySelector<SVGGElement>(`.blip[data-company="${name}"]`)!;
    return Math.hypot(...blip.style.transform.match(/-?\d+/g)!.map(Number));
  };
  expect(far("Giant Bank")).toBeLessThan(far("Small Bank"));
  fireEvent.click(screen.getByLabelText("For its size"));
  expect(far("Small Bank")).toBeLessThan(far("Giant Bank"));
});

test("every ranked company has its own direction on the radar", () => {
  const angles = Object.values(bearings);
  expect(new Set(angles).size).toBe(angles.length);
});

test("a chapter on the home page opens the matching dashboard page", () => {
  render(<Home summary={summary} />);
  const link = screen.getByRole("link", { name: "Explore the states" });
  expect(link.getAttribute("href")).toBe("#/dashboard/where");
  cleanup();
  render(<DashboardPage slug="where" />);
  expect(screen.getByRole("link", { name: "Where" }).getAttribute("aria-current")).toBe("page");
  const open = screen.getByRole("link", { name: "Open this page in Tableau" });
  expect(open.getAttribute("href")).toMatch(/^https:\/\/public\.tableau\.com\/views\/.+\/Where$/);
});

test("following a company shows both of its places", () => {
  render(<Home summary={summary} />);
  fireEvent.click(screen.getByRole("button", { name: "Small Bank" }));
  const panel = screen.getByRole("heading", { name: "Small Bank" }).parentElement!;
  expect(panel.textContent).toContain("3rd by count, 1st for its size, out of 3");
  expect(panel.textContent).toContain("$10.0 billion in deposits: 100 per $1 billion");
});

test("companies without a rank are listed with the reason", () => {
  render(<Home summary={summary} />);
  expect(order()).not.toContain("Odd Bank");
  expect(screen.getByText("Too few complaints", { exact: false })).toBeTruthy();
});

test("findings come from the numbers", () => {
  const [rising, replies] = findings(summary);
  expect(rising!.title).toBe("Complaint rates rose for 2 of 3 banks");
  expect(rising!.text).toContain("Small Bank rose fastest: 500 complaints became 1,000");
  expect(replies!.text).toContain("1 of 2 companies");
  expect(replies!.text).toContain("Giant Bank closed 20% with money or another fix");
});

test("a failed download explains what to do", async () => {
  vi.stubGlobal("fetch", () => Promise.resolve(new Response(null, { status: 404 })));
  render(<App />);
  expect(await screen.findByText("Check your connection, then reload the page.")).toBeTruthy();
});

test("numbers read naturally", () => {
  expect([1, 2, 3, 4, 11, 12, 21, 23].map(ordinal).join(" ")).toBe(
    "1st 2nd 3rd 4th 11th 12th 21st 23rd",
  );
  expect([rate(741.4), rate(9.85)]).toEqual(["741", "9.8"]);
  expect([share(99.97), share(100)]).toEqual(["99.9%", "100%"]);
  expect([change(17.7), change(-7.6), change(0.2), change(null)]).toEqual([
    "Up 18%",
    "Down 8%",
    "No change",
    "No earlier data",
  ]);
});

test("a company page shows its ranks, jumps and products", () => {
  render(<CompanyPage summary={summary} companies={companies} slug="giant-bank" />);
  const text = screen.getByRole("main").textContent!;
  expect(text).toContain("9,000 complaints from November 2025 to October 2026");
  expect(text).toContain("3rd of 3");
  expect(text).toContain("1 unusual jump since January 2026");
  expect(text).toContain("answered 99.9% of 9,000 closed complaints on time");
  // Two products under 1% are added together.
  expect(text).toContain("Everything else50");
});

test("the arrow keys read the chart month by month", () => {
  render(<CompanyPage summary={summary} companies={companies} slug="giant-bank" />);
  const chart = screen.getByRole("img");
  fireEvent.keyDown(chart, { key: "ArrowLeft" });
  fireEvent.keyDown(chart, { key: "ArrowLeft" });
  expect(screen.getByRole("status").textContent).toBe("400 in Feb 2026Unusual jump: 100 expected");
});

test("a company without a rank shows the reason instead of a number", () => {
  render(<CompanyPage summary={summary} companies={companies} slug="odd-bank" />);
  expect(screen.getAllByText("Not ranked")).toHaveLength(3);
  expect(screen.getAllByText("No size figure for this measure")).toHaveLength(2);
  expect(screen.getByText("Too few complaints")).toBeTruthy();
});

test("an unknown company points back to the list", () => {
  render(<CompanyPage summary={summary} companies={companies} slug="nobody" />);
  expect(screen.getByText(/not in the data/)).toBeTruthy();
});

test("comparing keeps each company once and offers a third", () => {
  render(
    <ComparePage summary={summary} companies={companies} slugs={["giant-bank", "odd-bank"]} />,
  );
  expect(screen.getAllByRole("combobox")).toHaveLength(3);
  expect(screen.getByText("Not ranked: Too few complaints")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Third company"), { target: { value: "Small Bank" } });
  expect(location.hash).toBe("#/compare/giant-bank/odd-bank/small-bank");
});

test("addresses survive a round trip", () => {
  expect(["M&T Bank", "U.S. Bank", "Rocket Mortgage (with Mr. Cooper)"].map(slugOf)).toEqual([
    "mt-bank",
    "us-bank",
    "rocket-mortgage-with-mr-cooper",
  ]);
  expect(parseRoute(compareLink(["Ally", "Ally", "PNC"]))).toEqual({
    page: "compare",
    slugs: ["ally", "pnc"],
  });
  expect(parseRoute("")).toEqual({ page: "home" });
});

test("the chart axis uses round numbers and always reaches the highest month", () => {
  expect(ticks(7930)).toEqual([0, 2000, 4000, 6000, 8000]);
  expect(ticks(95).at(-1)).toBeGreaterThanOrEqual(95);
  expect(ticks(0)).toEqual([0, 1]);
});

const COMPLAINT = "My servicer raised my payment because of an escrow shortage.";

function submit(text: string) {
  render(<ClassifyPage />);
  fireEvent.change(screen.getByLabelText("Complaint"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Find the product" }));
}

test("the classifier shows its answer, how sure it is and its clues", async () => {
  const ask = vi.fn(async (_url: string, _options: RequestInit) =>
    Response.json({
      guesses: [
        { product: "Mortgage", chance: 0.93 },
        { product: "Credit reporting or other personal consumer reports", chance: 0.05 },
        { product: "Student loan", chance: 0.004 },
      ],
      clues: ["escrow", "servicer"],
    }),
  );
  vi.stubGlobal("fetch", ask);
  submit(COMPLAINT);
  expect(await screen.findByRole("heading", { name: "Mortgage" })).toBeTruthy();
  const text = screen.getByRole("main").textContent!;
  expect(text).toContain("It is 93% sure. In testing, it was right about 95% of the time");
  expect(text).toContain("Credit reporting5%");
  expect(text).toContain("<1%");
  expect(screen.getByText("escrow")).toBeTruthy();
  // The text travels in the body, never in the address, where servers would log it.
  const [url, options] = ask.mock.calls.at(-1)!;
  expect(url.endsWith("/classify")).toBe(true);
  expect(JSON.parse(options.body as string)).toEqual({ text: COMPLAINT });
});

test("an unsure answer is left to a person", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json({ guesses: [{ product: "Debt collection", chance: 0.41 }], clues: [] }),
  );
  submit(COMPLAINT);
  expect(await screen.findByText(/so a person should decide/)).toBeTruthy();
});

test("a very short complaint is not sent", () => {
  const ask = vi.fn(async (_url: string) => Response.json({ status: "ready" }));
  vi.stubGlobal("fetch", ask);
  submit("Bad bank");
  expect(screen.getByText(/Write at least a sentence/)).toBeTruthy();
  // Opening the page wakes the server, but the text itself stays here.
  expect(ask.mock.calls.map(([url]) => new URL(url).pathname)).toEqual(["/health"]);
});

test("a service that does not answer says what to do", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
  submit(COMPLAINT);
  expect(await screen.findByText(/Wait a minute, then try again/)).toBeTruthy();
});
