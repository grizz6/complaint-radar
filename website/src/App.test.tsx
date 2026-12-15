import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";
import bearings from "./bearings.json";
import { answer, readsLikeComplaint } from "./ask";
import { AskBox } from "./AskBox";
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
  const [, body] = within(document.querySelector<HTMLElement>(".ranking")!).getAllByRole("rowgroup");
  return within(body!)
    .getAllByRole("button")
    .map((button) => button.textContent);
}

test("switching to size rearranges the ranking", () => {
  render(<Home summary={summary} companies={companies} />);
  expect(order()).toEqual(["Giant Bank", "Steady Bank", "Small Bank"]);
  fireEvent.click(screen.getByLabelText("For its size"));
  expect(order()).toEqual(["Small Bank", "Steady Bank", "Giant Bank"]);
});

test("on the radar, a higher place is closer to the center", () => {
  const { container } = render(<Home summary={summary} companies={companies} />);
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
  render(<Home summary={summary} companies={companies} />);
  const link = screen.getByRole("link", { name: "Explore the states by product" });
  expect(link.getAttribute("href")).toBe("#/dashboard/where");
  cleanup();
  render(<DashboardPage slug="where" />);
  expect(screen.getByRole("link", { name: "Where" }).getAttribute("aria-current")).toBe("page");
  expect(screen.getByRole("img").getAttribute("alt")).toContain("The South speaks up most");
});

test("the dashboard shows a picture until Tableau has drawn the page", () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  const { container } = render(<DashboardPage slug="where" />);
  const frame = container.querySelector("iframe")!;
  const tell = (data: string, origin = "https://public.tableau.com") =>
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", { data, origin, source: frame.contentWindow }),
      );
    });
  const box = container.querySelector(".viz")!;
  expect(box.className).toBe("viz loading");
  tell("tableau.completed", "https://example.com");
  expect(box.className).toBe("viz loading");
  tell('{"name":"vizloaderror","response":{"status":404}}');
  expect(box.className).toBe("viz missing");
  expect(screen.getByRole("status").textContent).toContain("not available right now");
  vi.useFakeTimers();
  tell("tableau.completed");
  act(() => vi.advanceTimersByTime(700));
  vi.useRealTimers();
  expect(box.className).toBe("viz live");
  // Tableau cannot tell the site when someone changes page in it, so the site has the button.
  expect(screen.getByRole("link", { name: "Next: one company" }).getAttribute("href")).toBe(
    "#/dashboard/one-company",
  );
});

test("following a company shows both of its places", () => {
  render(<Home summary={summary} companies={companies} />);
  fireEvent.click(screen.getByRole("button", { name: "Small Bank" }));
  const panel = screen.getByRole("heading", { name: "Small Bank" }).parentElement!;
  expect(panel.textContent).toContain("3rd by count, 1st for its size, out of 3");
  expect(panel.textContent).toContain("$10.0 billion in deposits: 100 per $1 billion");
});

test("companies without a rank are listed with the reason", () => {
  render(<Home summary={summary} companies={companies} />);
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

const COMPLAINT = "My servicer raised my payment because of an escrow shortage and will not explain it.";
const real: Summary = {
  ...summary,
  rankings: [
    row("JPMorgan Chase", 9000, 3000, { rate_change_pct: 10 }),
    row("Capital One", 8000, 100, { rate_change_pct: -8 }),
    row("Bank of America", 5000, 2000, { rate_change_pct: 38 }),
    row("Nelnet", 600, 1, { rank: null, not_ranked_reason: "Its bank is a small side business" }),
  ],
  responses: [
    { company: "JPMorgan Chase", closed_complaints: 9000, on_time_pct: 99.9, relief_pct: 15 },
    { company: "Capital One", closed_complaints: 8000, on_time_pct: 96, relief_pct: 40 },
  ],
};
const records: Companies = {
  "JPMorgan Chase": companies["Giant Bank"]!,
  Nelnet: { history: [], products: [{ product: "Student loan", complaints: 600 }] },
};
const reply = (question: string, about: string[] = []) =>
  answer(question, { summary: real, companies: records, about });

test("a question about one company uses its nickname and its numbers", () => {
  expect(reply("How is Chase doing?").text).toContain(
    "JPMorgan Chase drew 9,000 complaints in 12 months. That is 1st by count but 2nd of 3",
  );
  expect(reply("is bofa getting worse").text).toContain("Yes, it drew more complaints");
  expect(reply("Is Capital One getting worse?").text).toContain("No, it drew fewer complaints");
  expect(reply("How often does Chase give money back?").text).toContain("closed 15%");
  expect(reply("Did Chase have unusual jumps?").rows).toEqual([
    { name: "February 2026", value: 400, label: "400 (expected 100)" },
  ]);
});

test("it and they point to the company on the page", () => {
  expect(reply("Is it getting worse?", ["Bank of America"]).text).toContain("Bank of America");
  expect(reply("Who is highest for its size?", ["Bank of America"]).rows![0]!.name).toBe(
    "Capital One",
  );
});

test("best and worst follow the meaning of the question", () => {
  expect(reply("Who is the worst for its size?").rows![0]!.name).toBe("Capital One");
  expect(reply("Who has the fewest complaints for its size?").rows![0]!.name).toBe(
    "Bank of America",
  );
  expect(reply("Who gives money back most often?").rows![0]!.name).toBe("Capital One");
  expect(reply("Who gives money back least often?").rows![0]!.name).toBe("JPMorgan Chase");
});

test("comparing names both and says which is higher", () => {
  const { text, links } = reply("Compare Chase and Cap One");
  expect(text).toContain("Capital One draws more complaints for its size");
  expect(links![0]!.href).toBe("#/compare/jpmorgan-chase/capital-one");
});

test("West Virginia is not read as Virginia, and two states are compared", () => {
  expect(reply("How is West Virginia?").text).toMatch(/^West Virginia files/);
  expect(reply("Virginia vs West Virginia").rows).toHaveLength(2);
});

test("states are answered, and a small word is not read as a state", () => {
  expect(reply("How does Georgia compare?").text).toContain("per 100,000 people, 1st of 52");
  expect(reply("who is best in this or that").text).not.toContain("Oregon");
});

test("a company without a rank says why", () => {
  expect(reply("Tell me about Nelnet").text).toContain("its bank is a small side business");
});

test("advice and unknown questions are declined, with something useful instead", () => {
  expect(reply("Which bank should I choose?").text).toContain("I can't recommend a bank");
  const lost = reply("What is the weather tomorrow?");
  expect(lost.text).toContain("I can't answer that from this data");
  expect(lost.next!.length).toBeGreaterThan(0);
});

test("a merged name says where it is counted", () => {
  expect(reply("is discover bad?").text).toContain("Discover is counted with Capital One");
});

test("asking if a named bank is safe gives its record, not a verdict", () => {
  const { text } = reply("Is Chase safe?");
  expect(text).toContain("can't tell you whether a company is safe");
  expect(text).toContain("9,000 complaints");
});

test("a follow-up repeats the last topic for another company", () => {
  const first = reply("Who gives money back most often?");
  const next = answer("and Chase?", { summary: real, companies: records, before: first.topic });
  expect(next.text).toContain("JPMorgan Chase closed 15%");
});

test("a year or month is answered, and a year outside the data says so", () => {
  expect(reply("Chase complaints in February 2026").text).toContain(
    "JPMorgan Chase drew 400 complaints in February 2026",
  );
  expect(reply("How many complaints did Chase get in 2026?").text).toContain(
    "630 complaints in 2026, leaving out credit reporting. One month was an unusual jump: February 2026. Only 3 months",
  );
  expect(reply("Chase in 2019").text).toContain("There are no numbers for 2019");
});

test("a bank outside the data is named, not answered with someone else's numbers", () => {
  expect(reply("Is Chime getting worse?").text).toContain("Chime is not one of the");
});

test("a complaint that names a bank is still a complaint", () => {
  const { complaint } = reply(
    "Chase raised my mortgage payment without telling me and nobody will explain why",
  );
  expect(complaint).toBe(true);
});

test("a pasted complaint is told apart from a question", () => {
  expect(readsLikeComplaint(COMPLAINT)).toBe(true);
  expect(readsLikeComplaint("Which bank should I use for my mortgage if I want fewer problems?")).toBe(
    false,
  );
});

function openBox(question: string) {
  render(<AskBox route={{ page: "home" }} summary={real} companies={records} />);
  fireEvent.click(screen.getByRole("button", { name: "Ask a question" }));
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: question } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
}

test("the ask box answers, and remembers the company for the next question", () => {
  openBox("How is Chase doing?");
  expect(screen.getByRole("dialog").textContent).toContain("9,000 complaints in 12 months");
  fireEvent.change(screen.getByLabelText("Your question"), {
    target: { value: "How often do they give money back?" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(screen.getByRole("dialog").textContent).toContain("JPMorgan Chase closed 15%");
});

test("the newest of many questions is always in view, and the list stays short", () => {
  Object.defineProperty(HTMLElement.prototype, "offsetTop", {
    configurable: true,
    get(this: HTMLElement) {
      return this.matches(".turns li") ? [...this.parentElement!.children].indexOf(this) * 100 : 0;
    },
  });
  openBox("How is Chase doing?");
  for (let i = 0; i < 60; i++) {
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: `top ${i}` } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  }
  const list = document.querySelector(".turns")!;
  expect(list.children.length).toBe(40);
  expect(list.lastElementChild!.textContent).toContain("top 59");
  expect(list.scrollTop).toBe(39 * 100 - 12);
  delete (HTMLElement.prototype as { offsetTop?: number }).offsetTop;
});

test("a complaint is sent only after the visitor agrees", async () => {
  const send = vi.fn(async (_url: string, _options: RequestInit) =>
    Response.json({ guesses: [{ product: "Mortgage", chance: 0.93 }], clues: ["escrow"] }),
  );
  vi.stubGlobal("fetch", send);
  openBox(COMPLAINT);
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Find its product" }));
  expect(await screen.findByText("Mortgage")).toBeTruthy();
  expect(screen.getByRole("dialog").textContent).toContain("93% sure");
  // The text travels in the body, never in the address, where servers would log it.
  const [url, options] = send.mock.calls[0]!;
  expect(url.endsWith("/classify")).toBe(true);
  expect(JSON.parse(options.body as string)).toEqual({ text: COMPLAINT });
});

test("a classifier that does not answer says what to do", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
  openBox(COMPLAINT);
  fireEvent.click(screen.getByRole("button", { name: "Find its product" }));
  expect(await screen.findByText(/Wait a minute, then try again/)).toBeTruthy();
});
