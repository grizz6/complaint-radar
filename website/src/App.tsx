import { useEffect, useRef, useState } from "react";
import { ClassifyPage } from "./ClassifyPage";
import { CompanyPage } from "./CompanyPage";
import { ComparePage } from "./ComparePage";
import type { Companies, Summary } from "./data";
import { Home } from "./Home";
import { useRoute, type Route } from "./routes";

const REPO = "https://github.com/grizz6/complaint-radar";
const DASHBOARD =
  "https://public.tableau.com/app/profile/grishma.gajurel2394/viz/ComplaintRadar_17972048001850/Companyranking";
const PAGES = [
  { page: "home", link: "#/", name: "Ranking" },
  { page: "company", link: "#/company", name: "Look up a company" },
  { page: "compare", link: "#/compare", name: "Compare" },
  { page: "classify", link: "#/classify", name: "Try the classifier" },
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
  const shown = useRef(route.page);

  useEffect(() => {
    Promise.all([load<Summary>("summary"), load<Companies>("companies")])
      .then(([summary, companies]) => setData({ summary, companies }))
      .catch(() => setFailed(true));
  }, []);

  // A new page starts at the top. Choosing another company keeps the reader's place.
  useEffect(() => {
    document.title = `${PAGES.find((p) => p.page === route.page)!.name} | Complaint Radar`;
    if (shown.current !== route.page) window.scrollTo(0, 0);
    shown.current = route.page;
  }, [route.page]);

  return (
    <>
      <header>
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
      </header>
      {route.page === "classify" ? (
        <ClassifyPage />
      ) : failed ? (
        <main className="message">
          <h1>The complaint data did not load</h1>
          <p>Check your connection, then reload the page.</p>
        </main>
      ) : data ? (
        <Page route={route} {...data} />
      ) : (
        <main className="message">Loading the data</main>
      )}
      <footer>
        <ul>
          <li>
            <a href={DASHBOARD}>Interactive dashboard on Tableau</a>
          </li>
          <li>
            <a href={`${REPO}/tree/main/docs`}>Reports and methods</a>
          </li>
          <li>
            <a href={REPO}>Code on GitHub</a>
          </li>
        </ul>
        <p>
          Built by Grishma Gajurel with public data from the CFPB, FDIC and HMDA. Not affiliated
          with any agency or company shown.
        </p>
      </footer>
    </>
  );
}

function Page({ route, ...data }: { route: Route; summary: Summary; companies: Companies }) {
  if (route.page === "company") return <CompanyPage {...data} slug={route.slug} />;
  if (route.page === "compare") return <ComparePage {...data} slugs={route.slugs} />;
  return <Home summary={data.summary} />;
}
