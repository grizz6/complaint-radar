import { useEffect, useRef, useState } from "react";
import dashboard from "./dashboard.json";
import theRadar from "./posters/the-radar.webp";
import whatAndWhere from "./posters/what-and-where.webp";
import whoFixesIt from "./posters/who-fixes-it.webp";
import { companyLink, dashboardLink } from "./routes";
import { choose, loadTableau, openViz, TABLEAU, type Viz } from "./tableau";

const PROFILE = `${TABLEAU}/app/profile/grishma.gajurel2394`;
const PICTURES: Record<string, string> = {
  "the-radar": theRadar,
  "who-fixes-it": whoFixesIt,
  "what-and-where": whatAndWhere,
};
// The dashboard is drawn 1,200 pixels wide and shrinks to fit. On a phone its words would be too
// small to read or tap, so phones get the picture and a link.
const WIDTH = 1200;
const FITS = "(min-width: 46rem)";

// Tableau's own page names stay as they are, because the site uses them to change page.
const TABS: Record<string, string> = {
  "the-radar": "Who stands out",
  "who-fixes-it": "Who puts it right",
  "what-and-where": "US map",
};

type Page = (typeof dashboard.pages)[number];

// Tableau's own menu bar on top, and its note and Next button at the bottom, stay out of sight,
// because the site shows the same things itself.
const MENU = 54;
const END = 88;

/** The dashboard leaves out what is in brackets: "Rocket Mortgage (with Mr. Cooper)". */
const short = (company: string) => company.replace(/ \(.*\)$/, "");

export function DashboardPage({
  slug,
  chosen = null,
  banks = [],
  onChoose,
}: {
  slug: string | null;
  chosen?: string | null;
  banks?: string[];
  onChoose?: (company: string) => void;
}) {
  const page = dashboard.pages.find((p) => p.slug === slug) ?? dashboard.pages[0]!;
  const fits = useFits();
  const next = dashboard.pages[dashboard.pages.indexOf(page) + 1];
  return (
    <main className="dashboard">
      <h1>Explore the map and charts</h1>
      <p className="intro">
        Three linked pages, built in Tableau. Click a bank, a problem, a state or a switch, and the
        charts beside it follow. Data from {dashboard.period}.
      </p>
      <nav className="chapters-nav" aria-label="Dashboard pages">
        {dashboard.pages.map((p) => (
          <a
            key={p.slug}
            href={dashboardLink(p.slug)}
            aria-current={p === page ? "page" : undefined}
          >
            {TABS[p.slug] ?? p.name}
          </a>
        ))}
      </nav>
      {fits ? (
        <LivePage
          page={page}
          chosen={chosen}
          onChoose={(name) => {
            const bank = banks.find((b) => short(b) === name);
            if (bank) onChoose?.(bank);
          }}
        />
      ) : (
        <figure>
          <Picture page={page} />
          <figcaption>
            <a className="action" href={PROFILE}>
              See the interactive version on Tableau Public
            </a>
          </figcaption>
        </figure>
      )}
      <div className="viz-end">
        <p className="note">
          {page.note} A complaint is one customer's account, not proof of wrongdoing. Sources: CFPB,
          FDIC, HMDA and the Census Bureau.
        </p>
        <a className="action" href={next ? dashboardLink(next.slug) : "#/company"}>
          {next ? `Next: ${TABS[next.slug] ?? next.name}` : "Find a bank"}
        </a>
      </div>
    </main>
  );
}

function Picture({ page }: { page: Page }) {
  return (
    <img
      src={PICTURES[page.slug]}
      alt={`${page.headline} ${page.lead}`}
      width={WIDTH}
      height={page.height - MENU}
    />
  );
}

/**
 * Shows a picture at once, and the live dashboard when Tableau says it is ready. The dashboard is
 * loaded once and changes page inside itself, so a page opens in about half a second and the
 * chosen bank stays chosen. If Tableau is down, the picture stays.
 */
function LivePage({
  page,
  chosen,
  onChoose,
}: {
  page: Page;
  chosen: string | null;
  onChoose: (name: string) => void;
}) {
  const place = useRef<HTMLDivElement>(null);
  const viz = useRef<Viz | null>(null);
  const [state, setState] = useState<"loading" | "live" | "missing">("loading");
  const [turning, setTurning] = useState(false);
  const scale = useScale();
  const now = useRef({ page, chosen, onChoose, bank: "" });
  now.current = { ...now.current, page, chosen, onChoose };

  useEffect(() => {
    let left = false;
    const failed = () => !left && setState((was) => (was === "live" ? was : "missing"));
    const patience = setTimeout(failed, 30_000);
    loadTableau()
      .then(() => {
        if (left || !place.current) return;
        viz.current = openViz(place.current, now.current.page.view, {
          ready: async () => {
            // The published dashboard remembers the last click before it was saved. Start afresh,
            // with the bank chosen on the site. The picture stays until that is done.
            const { chosen: bank } = now.current;
            const start = { ...dashboard.start, ...(bank && { Company: short(bank) }) };
            now.current.bank = start.Company;
            if (viz.current) await choose(viz.current, start).catch(() => {});
            if (!left) setState("live");
          },
          failed,
          bank: (name) => {
            now.current.bank = name;
            now.current.onChoose(name);
          },
          page: (name) => {
            const opened = dashboard.pages.find((p) => p.name === name);
            if (opened && opened !== now.current.page) location.hash = dashboardLink(opened.slug);
          },
        });
      })
      .catch(failed);
    return () => {
      left = true;
      clearTimeout(patience);
      viz.current?.remove();
      viz.current = null;
    };
  }, []);

  useEffect(() => {
    const workbook = viz.current?.workbook;
    if (state !== "live" || !workbook || workbook.activeSheet.name === page.name) return;
    setTurning(true);
    workbook
      .activateSheetAsync(page.name)
      .catch(() => setState("missing"))
      .finally(() => setTurning(false));
  }, [page, state]);

  useEffect(() => {
    const name = chosen && short(chosen);
    if (state !== "live" || !name || name === now.current.bank) return;
    now.current.bank = name;
    if (viz.current) choose(viz.current, { Company: name }).catch(() => {});
  }, [chosen, state]);

  // Taller than the page, so Tableau never needs a scroll bar of its own.
  useEffect(() => {
    if (viz.current) viz.current.height = `${page.height + 60}px`;
  }, [page, state]);

  return (
    <>
      <p className="viz-state note" role="status">
        {state === "loading" ? (
          "This is a picture while the interactive page loads."
        ) : state === "missing" ? (
          <>
            This is a picture. The interactive page is not available right now.{" "}
            <a href={PROFILE}>Try it on Tableau Public</a>
          </>
        ) : chosen ? (
          <>
            Following <strong>{short(chosen)}</strong>.{" "}
            <a href={companyLink(chosen)}>Open its page</a>
          </>
        ) : (
          "Click any mark. Point at one for its numbers."
        )}
      </p>
      <div
        className={`viz ${state}${turning ? " turning" : ""}`}
        style={{ width: WIDTH * scale, height: (page.height - MENU - END) * scale }}
      >
        {state !== "live" && <Picture page={page} />}
        <div
          ref={place}
          className="viz-stage"
          style={{ transform: scale < 1 ? `scale(${scale})` : undefined }}
          aria-hidden={state !== "live"}
        />
      </div>
    </>
  );
}

/** How much the dashboard has to shrink to fit between the edges of the window. */
function useScale(): number {
  const measure = () => Math.min(1, (document.documentElement.clientWidth - 32) / WIDTH);
  const [scale, setScale] = useState(measure);
  useEffect(() => {
    const update = () => setScale(measure());
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return scale > 0 ? scale : 1;
}

function useFits(): boolean {
  const [fits, setFits] = useState(() => window.matchMedia?.(FITS).matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.(FITS);
    const update = () => setFits(query.matches);
    query?.addEventListener("change", update);
    return () => query?.removeEventListener("change", update);
  }, []);
  return fits;
}
