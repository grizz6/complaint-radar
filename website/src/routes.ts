import { useEffect, useState } from "react";

/** Addresses live after the #, so the host serves one real page and needs no redirect rules. */
export type Route =
  | { page: "home"; slug: string | null }
  | { page: "company"; slug: string | null }
  | { page: "compare"; slugs: string[] }
  | { page: "dashboard"; slug: string | null };

export function slugOf(company: string): string {
  return company
    .toLowerCase()
    .replaceAll("&", "")
    .replaceAll(".", "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

export function parseRoute(hash: string): Route {
  const [page, ...rest] = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (page === "company" || page === "dashboard") return { page, slug: rest[0] ?? null };
  if (page === "compare") return { page, slugs: rest.slice(0, 3) };
  return { page: "home", slug: page === "radar" ? (rest[0] ?? null) : null };
}

export const companyLink = (company: string) => `#/company/${slugOf(company)}`;
export const radarLink = (company: string) => `#/radar/${slugOf(company)}`;
export const dashboardLink = (slug: string) => `#/dashboard/${slug}`;
export const compareLink = (companies: string[]) =>
  `#/compare/${[...new Set(companies.map(slugOf))].join("/")}`;

export function useRoute(): Route {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const update = () => setHash(location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return parseRoute(hash);
}
