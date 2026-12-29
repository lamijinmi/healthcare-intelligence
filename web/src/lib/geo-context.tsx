"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, useCallback, useContext, useMemo, type ReactNode } from "react";

import { DEFAULT_GEO, geoName, isGeo } from "@/lib/geo";

interface GeoContextValue {
  geo: string;
  geoLabel: string;
  isNational: boolean;
  setGeo: (next: string) => void;
}

const GeoContext = createContext<GeoContextValue | null>(null);

/** Focus geography lives in the URL (?state=GA) so every view is shareable. */
export function GeoProvider({ children }: { children: ReactNode }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("state")?.toUpperCase() ?? null;
  const geo = isGeo(raw) ? raw : DEFAULT_GEO;

  const setGeo = useCallback(
    (next: string) => {
      if (!isGeo(next)) return;
      const query = new URLSearchParams(params.toString());
      query.set("state", next);
      router.replace(`${pathname}?${query}`, { scroll: false });
    },
    [params, pathname, router],
  );

  const value = useMemo(() => ({ geo, geoLabel: geoName(geo), isNational: geo === "US", setGeo }), [geo, setGeo]);
  return <GeoContext.Provider value={value}>{children}</GeoContext.Provider>;
}

export function useGeo(): GeoContextValue {
  const ctx = useContext(GeoContext);
  if (!ctx) throw new Error("useGeo must be used inside <GeoProvider>");
  return ctx;
}

/** Append the current geography to an internal link. */
export function withGeo(href: string, geo: string): string {
  return `${href}${href.includes("?") ? "&" : "?"}state=${geo}`;
}
