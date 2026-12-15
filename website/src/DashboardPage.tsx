import { useEffect, useState } from "react";
import dashboard from "./dashboard.json";
import gettingWorse from "./posters/getting-worse.webp";
import oneCompany from "./posters/one-company.webp";
import theRadar from "./posters/the-radar.webp";
import whatGoesWrong from "./posters/what-goes-wrong.webp";
import where from "./posters/where.webp";
import { dashboardLink } from "./routes";

const WORKBOOK = "https://public.tableau.com/views/ComplaintRadar_17972048001850";
const PICTURES: Record<string, string> = {
  "the-radar": theRadar,
  "getting-worse": gettingWorse,
  "what-goes-wrong": whatGoesWrong,
  where,
  "one-company": oneCompany,
};
// The dashboard is drawn 1,200 pixels wide. Smaller screens get a picture and a link instead.
const FITS = "(min-width: 76rem)";

export function DashboardPage({ slug }: { slug: string | null }) {
  const page = dashboard.pages.find((p) => p.slug === slug) ?? dashboard.pages[0]!;
  const fits = useFits();
  const address = `${WORKBOOK}/${page.view}`;
  return (
    <main className="dashboard">
      <div className="dashboard-top">
        <h1>The story in five pages</h1>
        <p>
          The full picture, built in Tableau: every company month by month, what people report, and
          where they live. Point at any mark for its numbers. Data from {dashboard.period}.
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
        // Tableau takes a few seconds to load. Until then, the same page shows as a picture.
        <div className="viz" style={{ backgroundImage: `url(${PICTURES[page.slug]})` }}>
          <iframe
            key={page.slug}
            title={`${page.name}: ${page.headline}`}
            src={`${address}?:embed=y&:showVizHome=no&:toolbar=n&:tabs=n`}
            height={page.height}
          />
        </div>
      ) : (
        <figure>
          <a href={address}>
            <img
              src={PICTURES[page.slug]}
              alt={`${page.headline}. ${page.lead}`}
              width={1200}
              height={page.height - 54}
            />
          </a>
          <figcaption>
            <a className="action" href={address}>
              Open this page in Tableau
            </a>
          </figcaption>
        </figure>
      )}
    </main>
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
