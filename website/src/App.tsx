import { useEffect, useRef, useState } from "react";
import { AskBar, AskBox, AskButton } from "./AskBox";
import { CompanyPage } from "./CompanyPage";
import { ComparePage } from "./ComparePage";
import { DashboardPage } from "./DashboardPage";
import type { Companies, Summary } from "./data";
import { Home } from "./Home";
import { useRoute, type Route } from "./routes";

// "extra" is left out on phones, where all four have to fit in one line.
const PAGES = [
  { page: "home", link: "#/", name: "Rankings", extra: "" },
  { page: "company", link: "#/company", name: "Find", extra: " a bank" },
  { page: "compare", link: "#/compare", name: "Compare", extra: " banks" },
  { page: "dashboard", link: "#/dashboard", name: "Map", extra: " and charts" },
] as const;

async function load<T>(name: string): Promise<T> {
  const response = await fetch(`${import.meta.env.BASE_URL}data/${name}.json`);
  if (!response.ok) throw new Error(`${name}.json: ${response.status}`);
  return response.json();
}

export function App() {
  const route = useRoute();
  const [data, setData] = useState<{ summary: Summary; companies: Companies } | null>(null);
  const [failed, setFailed] = useState(false);
  // The last bank someone looked at stays chosen on the radar and in the dashboard.
  const [chosen, setChosen] = useState<string | null>(null);
  // Each dashboard page counts as a page of its own.
  const here = route.page === "dashboard" ? `dashboard/${route.slug}` : route.page;
  const shown = useRef(here);

  useEffect(() => {
    Promise.all([load<Summary>("summary"), load<Companies>("companies")])
      .then(([summary, companies]) => setData({ summary, companies }))
      .catch(() => setFailed(true));
  }, []);

  // A new page starts at the top. Choosing another company keeps the reader's place.
  useEffect(() => {
    const { name, extra } = PAGES.find((p) => p.page === route.page)!;
    document.title = `${name}${extra} | Complaint Radar`;
    if (shown.current !== here) window.scrollTo(0, 0);
    shown.current = here;
  }, [route.page, here]);

  return (
    <AskBox route={route} data={data}>
      <header className="top">
        <div className="bar-inner">
          <a className="site" href="#/">
            <Mark />
            Complaint Radar
          </a>
          <nav aria-label="Pages">
            {PAGES.map(({ page, link, name, extra }) => (
              <a
                key={page}
                href={link}
                aria-label={name + extra}
                aria-current={page === route.page ? "page" : undefined}
              >
                {name}
                {extra && <span>{extra}</span>}
              </a>
            ))}
          </nav>
          <AskButton />
        </div>
      </header>
      {route.page === "dashboard" ? (
        <DashboardPage
          slug={route.slug}
          chosen={chosen}
          banks={data ? Object.keys(data.companies) : []}
          onChoose={setChosen}
        />
      ) : failed ? (
        <main className="message">
          <h1>The complaint data did not load</h1>
          <p>Check your connection, then reload the page.</p>
        </main>
      ) : data ? (
        <Page route={route} {...data} chosen={chosen} onChoose={setChosen} />
      ) : (
        <main className="message">Loading the data</main>
      )}
      {data && route.page !== "home" && (
        <aside className="ask-end">
          <AskBar title="Still wondering about something?" />
        </aside>
      )}
      <Footer />
    </AskBox>
  );
}

function Mark() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="10.5" />
      <circle cx="12" cy="12" r="5.5" />
      <circle className="blip-mark" cx="15" cy="9.5" r="3" />
    </svg>
  );
}

const SOURCES = [
  {
    name: "Complaints: CFPB",
    link: "https://www.consumerfinance.gov/data-research/consumer-complaints/",
  },
  { name: "Bank size: FDIC", link: "https://banks.data.fdic.gov/bankfind-suite/" },
  { name: "Home loans: HMDA", link: "https://ffiec.cfpb.gov/data-browser/" },
  {
    name: "Population: Census Bureau",
    link: "https://www.census.gov/programs-surveys/popest.html",
  },
];

function Footer() {
  return (
    <footer>
      <div className="footer-inner">
        <p className="footer-say">
          <strong>Complaint Radar</strong>
          Built by Grishma Gajurel. A complaint is one customer's account, not proof of wrongdoing.
          Not affiliated with any agency or company shown.
        </p>
        <nav aria-label="Pages, again">
          <h2>Explore</h2>
          {PAGES.map(({ page, link, name, extra }) => (
            <a key={page} href={link}>
              {name + extra}
            </a>
          ))}
        </nav>
        <nav aria-label="Sources">
          <h2>Public data</h2>
          {SOURCES.map(({ name, link }) => (
            <a key={link} href={link}>
              {name}
            </a>
          ))}
        </nav>
      </div>
    </footer>
  );
}

function Page({
  route,
  summary,
  companies,
  chosen,
  onChoose,
}: {
  route: Route;
  summary: Summary;
  companies: Companies;
  chosen: string | null;
  onChoose: (company: string) => void;
}) {
  const data = { summary, companies };
  if (route.page === "company")
    return <CompanyPage {...data} slug={route.slug} onChoose={onChoose} />;
  if (route.page === "compare") return <ComparePage {...data} slugs={route.slugs} />;
  const slug = route.page === "home" ? route.slug : null;
  return <Home key={slug} summary={summary} slug={slug} chosen={chosen} onChoose={onChoose} />;
}
