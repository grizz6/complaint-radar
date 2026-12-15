import { useEffect, useRef, useState } from "react";
import dashboard from "./dashboard.json";
import gettingWorse from "./posters/getting-worse.webp";
import oneCompany from "./posters/one-company.webp";
import theRadar from "./posters/the-radar.webp";
import whatGoesWrong from "./posters/what-goes-wrong.webp";
import where from "./posters/where.webp";
import { dashboardLink } from "./routes";

const TABLEAU = "https://public.tableau.com";
const WORKBOOK = `${TABLEAU}/views/ComplaintRadar_17972048001850`;
const PROFILE = `${TABLEAU}/app/profile/grishma.gajurel2394`;
const PICTURES: Record<string, string> = {
  "the-radar": theRadar,
  "getting-worse": gettingWorse,
  "what-goes-wrong": whatGoesWrong,
  where,
  "one-company": oneCompany,
};
// The dashboard is drawn 1,200 pixels wide. Smaller screens get the picture and a link.
const FITS = "(min-width: 76rem)";

type Page = (typeof dashboard.pages)[number];

// Tableau's own menu bar on top, and its note and Next button at the bottom, stay out of sight.
// The site shows the same things itself, because it cannot see when someone changes page there.
const MENU = 54;
const END = 88;

export function DashboardPage({ slug }: { slug: string | null }) {
  const page = dashboard.pages.find((p) => p.slug === slug) ?? dashboard.pages[0]!;
  const fits = useFits();
  const next = dashboard.pages[dashboard.pages.indexOf(page) + 1];
  return (
    <main className="dashboard">
      <div className="dashboard-top">
        <h1>The story in five pages</h1>
        <p>
          The full picture, built in Tableau: every company month by month, what people report, and
          where they live. Data from {dashboard.period}.
        </p>
      </div>
      <nav className="chapters-nav" aria-label="Dashboard pages">
        {dashboard.pages.map((p) => (
          <a
            key={p.slug}
            href={dashboardLink(p.slug)}
            aria-current={p === page ? "page" : undefined}
          >
            {p.name}
          </a>
        ))}
      </nav>
      {fits ? (
        <LivePage key={page.slug} page={page} />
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
        <p>
          {page.note} A complaint is one customer's account, not proof of wrongdoing. Sources: CFPB,
          FDIC, HMDA and the Census Bureau.
        </p>
        <a className="action" href={next ? dashboardLink(next.slug) : "#/company"}>
          {next ? `Next: ${next.name.toLowerCase()}` : "Look up a company"}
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
      width={1200}
      height={page.height - MENU}
    />
  );
}

/**
 * Shows a picture of the page at once, and the live Tableau page only after Tableau says it has
 * finished drawing. If Tableau is down or the page is not published, the picture stays.
 */
function LivePage({ page }: { page: Page }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [state, setState] = useState<"loading" | "live" | "missing">("loading");

  useEffect(() => {
    let drawing: ReturnType<typeof setTimeout> | undefined;
    const listen = (event: MessageEvent) => {
      if (event.origin !== TABLEAU || event.source !== frame.current?.contentWindow) return;
      const said = typeof event.data === "string" ? event.data : JSON.stringify(event.data);
      if (said.includes("vizloaderror")) setState("missing");
      else if (said.startsWith("tableau.completed")) {
        // Its loading sign fades for a moment after this.
        clearTimeout(drawing);
        drawing = setTimeout(() => setState("live"), 600);
      }
      // Tableau skips "completed" for some pages it has drawn before, but always says when a page
      // exists. A few seconds after that, it is on screen.
      else if (said.startsWith("api.FirstVizSizeKnownEvent"))
        drawing = setTimeout(() => setState("live"), 3000);
    };
    window.addEventListener("message", listen);
    const patience = setTimeout(
      () => setState((now) => (now === "loading" ? "missing" : now)),
      30_000,
    );
    return () => {
      window.removeEventListener("message", listen);
      clearTimeout(patience);
      clearTimeout(drawing);
    };
  }, []);

  return (
    <>
      <p className="viz-state" role="status">
        {state === "live"
          ? "Interactive. Point at any mark for its numbers."
          : state === "loading"
            ? "This is a picture while the interactive page loads."
            : "This is a picture. The interactive page is not available right now."}
      </p>
      <div className={`viz ${state}`} style={{ height: page.height - MENU - END }}>
        <Picture page={page} />
        <iframe
          ref={frame}
          title={`${page.name}: ${page.headline}`}
          src={`${WORKBOOK}/${page.view}?:embed=y&:showVizHome=no&:toolbar=n&:tabs=n`}
          // Taller than the page, so Tableau never needs a scroll bar of its own.
          height={page.height + 60}
          tabIndex={state === "live" ? undefined : -1}
          aria-hidden={state !== "live"}
        />
      </div>
    </>
  );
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
