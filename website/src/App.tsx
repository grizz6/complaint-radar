import { useEffect, useRef, useState } from "react";
import { AskBox } from "./AskBox";
import { CompanyPage } from "./CompanyPage";
import { ComparePage } from "./ComparePage";
import { DashboardPage } from "./DashboardPage";
import type { Companies, Summary } from "./data";
import { Home } from "./Home";
import { useRoute, type Route } from "./routes";

const PAGES = [
  { page: "home", link: "#/", name: "The radar" },
  { page: "company", link: "#/company", name: "Look up a bank" },
  { page: "compare", link: "#/compare", name: "Compare" },
  { page: "dashboard", link: "#/dashboard", name: "Dashboard" },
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
    document.title = `${PAGES.find((p) => p.page === route.page)!.name} | Complaint Radar`;
    if (shown.current !== here) window.scrollTo(0, 0);
    shown.current = here;
  }, [route.page, here]);

  return (
    <>
      <header>
        <div className="bar-inner">
        <a className="site" href="#/">
          Complaint Radar
        </a>
        <nav aria-label="Pages">
          {PAGES.map(({ page, link, name }) => (
            <a key={page} href={link} aria-current={page === route.page ? "page" : undefined}>
              {name}
            </a>
          ))}
        </nav>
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
      {data && <AskBox route={route} {...data} />}
      <footer>
        <p>
          Built by Grishma Gajurel with public data from the CFPB, FDIC and HMDA. Not affiliated
          with any agency or company shown.
        </p>
      </footer>
    </>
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
  return (
    <Home key={slug} summary={summary} slug={slug} chosen={chosen} onChoose={onChoose} />
  );
}
