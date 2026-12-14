import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App, Home } from "./App";
import { change, ordinal, rate, type Ranking, type Summary } from "./data";
import { findings } from "./findings";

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
    { company: "Giant Bank", closed_complaints: 9000, on_time_pct: 99.9 },
    { company: "Small Bank", closed_complaints: 1000, on_time_pct: 95.5 },
  ],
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
  expect([change(17.7), change(-7.6), change(0.2), change(null)]).toEqual([
    "Up 18%",
    "Down 8%",
    "No change",
    "No earlier data",
  ]);
});
