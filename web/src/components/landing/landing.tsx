"use client";

import Link from "next/link";
import { Fragment, useMemo, useState, type ReactNode } from "react";

import { Choropleth } from "@/components/charts/choropleth";
import { BarList, type BarRow } from "@/components/charts/simple";
import { CountyLabel, useCountyProfile } from "@/components/data/facts-label";
import { ErrorState, LoadingBlock } from "@/components/data/panel";
import { SourceLabel, sourceName } from "@/components/data/record";
import { NAV } from "@/components/shell/nav";
import { useMissingData } from "@/components/shell/needs-data";
import { Wordmark } from "@/components/shell/wordmark";
import { Select } from "@/components/ui/controls";
import { apiGet } from "@/lib/api";
import { chart } from "@/lib/chart";
import { fmtMoney, fmtNum, fmtPct, median } from "@/lib/format";
import { geoName, placeName, STATES, unpublishedStates } from "@/lib/geo";
import { describeSearch, parseSearchParams } from "@/lib/trials";
import type { CountyValue, GeoJson, Overview, SourceRecord, TrialSearchRecord } from "@/lib/types";
import { useApi } from "@/lib/use-api";

import { CountyPicker, type Place } from "./county-picker";

const MEASURES = [
  { value: "DIABETES", label: "Diabetes" },
  { value: "OBESITY", label: "Obesity" },
  { value: "LPA", label: "No physical activity" },
  { value: "ACCESS2", label: "No health insurance" },
  { value: "CSMOKING", label: "Smoking" },
  { value: "DEPRESSION", label: "Depression" },
];

function useCounties(measureId: string) {
  // Same key as the Overview screen, so opening it afterwards is instant.
  return useApi<CountyValue[]>(`places:${measureId}:CrdPrv:US`, (s) => apiGet("/api/places/counties", { measure_id: measureId, value_type: "CrdPrv" }, s));
}

/** One plain sentence comparing two counties, which admits it when the estimates overlap. */
export function compareCounties(a: Place, b: Place): string {
  if (a.county_fips === b.county_fips || !a.value || !b.value) return "Pick two counties to compare them.";
  const [lo, hi] = a.value <= b.value ? [a, b] : [b, a];
  if (a.value === b.value) return `Diabetes is equally common in ${a.place} and ${b.place}.`;
  const ratio = (hi.value as number) / (lo.value as number);
  if (hi.low_ci != null && lo.high_ci != null && hi.low_ci <= lo.high_ci) return `${hi.place} has the higher diabetes estimate, but the likely ranges overlap, so the gap may not be real.`;
  return `Diabetes is ${ratio.toFixed(1)} times as common in ${hi.place} as in ${lo.place}.`;
}

function Compare({ noData }: { noData: boolean }) {
  const counties = useCounties("DIABETES");
  const [first, setFirst] = useState("13219"); // Oconee, Georgia: among the state's lowest diabetes rates
  const [second, setSecond] = useState("13243"); // Randolph, Georgia: the highest
  // The labels below use these too. Asking now means they don't wait for the full county list first.
  useCountyProfile(first, "CrdPrv");
  useCountyProfile(second, "CrdPrv");
  const places = useMemo<Place[]>(() => (counties.data?.data ?? []).map((c) => ({ ...c, place: `${placeName(c.county_fips, c.county_name)}, ${c.state_abbr}` })), [counties.data]);
  const a = places.find((p) => p.county_fips === first);
  const b = places.find((p) => p.county_fips === second);

  return (
    <header className="on-pink bg-pink">
      <div className="mx-auto max-w-[84rem] px-4 pt-6 pb-14 sm:px-6 lg:px-10">
        <nav aria-label="Main" className="flex flex-wrap items-center justify-between gap-x-8 gap-y-2">
          <Link href="/" aria-label="Healthcare Intelligence, home">
            <Wordmark />
          </Link>
          <ul className="flex flex-wrap gap-x-5 text-[15px] font-bold">
            {NAV.map((item) => (
              <li key={item.href}>
                <Link href={`${item.href}?state=GA`} className="underline-offset-4 hover:underline">
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div className="mt-10 grid gap-8 md:grid-cols-2 xl:mt-14 xl:grid-cols-[minmax(0,1fr)_22rem_22rem]">
          <div className="md:col-span-2 xl:col-span-1">
            <h1 className="text-[clamp(2.75rem,5.6vw,4.75rem)] leading-[0.94] tracking-[-0.035em]">Read the label on a county.</h1>
            {a && b ? (
              <>
                <p className="mt-6 max-w-[26rem] text-xl leading-snug" aria-live="polite">
                  {compareCounties(a, b)}
                </p>
                <div className="mt-6 grid max-w-[26rem] gap-4 md:max-w-none md:grid-cols-2 md:gap-8 xl:max-w-[26rem] xl:grid-cols-1 xl:gap-4">
                  <CountyPicker label="First county" places={places} value={a} onPick={setFirst} />
                  <CountyPicker label="Second county" places={places} value={b} onPick={setSecond} />
                </div>
                <p className="mt-3 max-w-[26rem] text-caption md:max-w-none xl:max-w-[26rem]">{unpublishedStates(places.map((p) => p.state_abbr), "diabetes")}</p>
              </>
            ) : counties.error ? (
              <p className="mt-6 max-w-[26rem] text-xl leading-snug">The county figures didn’t load. The box below says what to do.</p>
            ) : noData ? (
              <p className="mt-6 max-w-[26rem] text-xl leading-snug">
                There’s no county data on this computer yet.{" "}
                <Link href="/workspace?state=GA" className="font-black underline underline-offset-4">
                  Open the workspace to download it
                </Link>
                .
              </p>
            ) : null}
          </div>
          {a && b ? [a, b].map((p, i) => <CountyLabel key={i} fips={p.county_fips} place={p.place} population={p.total_population} />) : null}
        </div>
      </div>
    </header>
  );
}

/** The five highest and five lowest counties, or all of them in a small state, with the U.S. rate in its place. */
export function extremes(counties: BarRow[], us: number | null | undefined): BarRow[] {
  const sorted = [...counties].sort((a, b) => b.value - a.value);
  const picked = sorted.length > 10 ? [...sorted.slice(0, 5), ...sorted.slice(-5)] : sorted;
  return us == null ? picked : [...picked, { id: "us", label: "United States", value: us, color: chart.reference }].sort((a, b) => b.value - a.value);
}

function EveryCounty({ state, onState }: { state: string; onState: (st: string) => void }) {
  const [measureId, setMeasureId] = useState("DIABETES");
  const counties = useCounties(measureId);
  const measure = MEASURES.find((m) => m.value === measureId)?.label ?? "";
  const shapes = useApi<GeoJson>(`geo:counties:${state}`, (s) => apiGet(`/api/geo/counties/${state}`, undefined, s));
  const published = useMemo(() => (counties.data?.data ?? []).filter((c) => c.value != null), [counties.data]);
  const mine = useMemo(
    () => published.filter((c) => c.state_abbr === state).map((c) => ({ id: c.county_fips, label: placeName(c.county_fips, c.county_name), value: c.value as number })),
    [published, state],
  );
  const values = useMemo(() => new Map(mine.map((c) => [c.id, c.value])), [mine]);
  const name = geoName(state);
  const us = (counties.data?.meta.summary as { us_modeled?: number | null } | undefined)?.us_modeled;
  return (
    <section aria-label={`${measure} by county`}>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h2 className="text-[2rem] leading-none">{measure}, county by county</h2>
        <div className="flex flex-wrap gap-3">
          <Select label="Measure" value={measureId} onChange={setMeasureId} options={MEASURES} className="w-56" />
          <Select label="State" value={state} onChange={onState} options={STATES.map((s) => ({ value: s.abbr, label: s.name }))} className="w-48" />
        </div>
      </div>
      <div className="mt-10">
        {counties.error ? (
          <ErrorState error={counties.error} onRetry={counties.reload} />
        ) : !published.length ? (
          <LoadingBlock rows={6} />
        ) : (
          <>
            {mine.length ? (
              <div className="grid gap-x-12 gap-y-10 lg:grid-cols-2">
                <div>
                  <h3 className="mb-4 text-xl">Where it’s common in {name}</h3>
                  {shapes.data ? (
                    <Choropleth geojson={shapes.data.data} values={values} format={(v) => fmtPct(v)} legendTitle="Share of adults" label={`Map of ${measure.toLowerCase()} by county in ${name}. The chart next to it gives the highest and lowest counties.`} />
                  ) : shapes.error ? (
                    <ErrorState error={shapes.error} onRetry={shapes.reload} />
                  ) : (
                    <LoadingBlock rows={6} />
                  )}
                </div>
                <div>
                  <h3 className="mb-4 text-xl">{mine.length > 10 ? "The five highest and five lowest counties" : "Every county, highest first"}</h3>
                  <BarList rows={extremes(mine, us)} label={`${measure} in ${name} counties and the United States`} labelWidth="9rem" format={(v) => fmtPct(v)} />
                  <p className="mt-6">
                    {mine.length > 2 ? `The middle county in ${name} is at ${fmtPct(median(mine.map((c) => c.value)))}. ` : null}
                    <Link href={`/workspace/public-health?state=${state}&measure=${measureId}&estimate=CrdPrv`} className="font-black underline underline-offset-4 hover:text-accent">
                      See every county in {name}
                    </Link>
                  </p>
                </div>
              </div>
            ) : (
              <p>{name} has no published counties for this measure.</p>
            )}
            <p className="mt-6 max-w-[60ch]">{unpublishedStates(published.map((c) => c.state_abbr), measure.toLowerCase())}</p>
            <SourceLabel sources={counties.data?.meta.sources} />
          </>
        )}
      </div>
    </section>
  );
}

function StateRow({ label, value, detail, href }: { label: string; value: ReactNode; detail: string; href: string }) {
  return (
    <li className="border-t border-ink">
      <Link href={href} className="flex flex-wrap items-baseline justify-between gap-x-6 py-3 hover:bg-pink-soft">
        <span>
          <span className="text-lg font-black underline decoration-1 underline-offset-4">{label}</span> <span>{detail}</span>
        </span>
        <span className="tabular text-2xl font-black tracking-[-0.03em]">{value}</span>
      </Link>
    </li>
  );
}

function StateFacts({ state }: { state: string }) {
  const name = geoName(state);
  const overview = useApi<Overview>(`overview:${state}`, (s) => apiGet("/api/overview", { geo: state }, s));
  const searches = useApi<TrialSearchRecord[]>("trial-searches", (s) => apiGet("/api/trials/searches", undefined, s));
  const o = overview.data?.data;
  // Only an unfiltered search supports "studies", without a list of qualifiers.
  const search = (searches.data?.data ?? []).find((s) => {
    const p = parseSearchParams(s.params);
    return p.state === name && !p.statuses.length && !p.phases.length;
  });
  const wait = overview.error ? "—" : "…";
  return (
    <section aria-label={`More about ${name}`}>
      <h2 className="border-b-[12px] border-ink pb-3 text-[2rem] leading-none">What else is on file for {name}</h2>
      <ul className="border-b border-ink">
        <StateRow label="Diabetes" detail="among adults, from CDC’s yearly survey" value={o?.diabetes?.value != null ? fmtPct(o.diabetes.value) : wait} href={`/workspace?state=${state}`} />
        <StateRow label="Hospitals" detail="with a star rating from Medicare" value={o ? `${fmtNum(o.hospitals.rated)} of ${fmtNum(o.hospitals.total)}` : wait} href={`/workspace/hospitals?state=${state}`} />
        <StateRow label="Medicare spending" detail={`per person${o?.spending ? ` in ${o.spending.year}` : ""}, adjusted for local prices`} value={o?.spending ? fmtMoney(o.spending.std_per_capita) : wait} href={`/workspace/hospitals?state=${state}&view=spending`} />
        <StateRow
          label="Clinical trials"
          detail={search ? `on ${describeSearch(search.params).title.toLowerCase()} with a site in ${name}` : "by condition, drug or place"}
          value={search ? fmtNum(search.total_count ?? search.fetched_count) : "Search"}
          href={`/workspace/trials?state=${state}${search ? `&search=${search.search_key}` : ""}`}
        />
      </ul>
    </section>
  );
}

/** Food labels already have a place for "what is this made of": the ingredients panel. */
function Ingredients() {
  const sources = useApi<SourceRecord[]>("sources", (s) => apiGet("/api/sources", undefined, s));
  // The CDC dictionary only defines measures; it supplies no figures.
  const list = (sources.data?.data ?? []).filter((s) => s.key !== "cdc_places_dictionary");
  return (
    <section aria-label="Ingredients" className="max-w-[60rem] border-2 border-ink p-4 text-lg leading-relaxed sm:p-6">
      <p>
        <b className="font-black">Ingredients: </b>
        {list.map((s, i) => (
          <Fragment key={s.key}>
            <a href={s.landing_page} target="_blank" rel="noopener noreferrer" className="underline decoration-1 underline-offset-4 hover:text-accent">
              {sourceName(s)}
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
            {i < list.length - 1 ? ", " : "."}
          </Fragment>
        ))}
        {sources.error ? sources.error.guidance : null}
      </p>
      <p className="mt-3">
        <b className="font-black">Contains: </b>survey estimates and statistical models. May be missing counties that CDC or CMS did not publish.
      </p>
      <p className="mt-3">
        <Link href="/workspace/sources" className="font-black underline underline-offset-4 hover:text-accent">
          See dates and gaps for each source
        </Link>
      </p>
    </section>
  );
}

export function Landing() {
  const [state, setState] = useState("GA");
  const noData = useMissingData(["cdc_places_county"]).length > 0;
  return (
    <>
      <a href="#more" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:bg-ink focus:px-3 focus:py-2 focus:text-on-ink">
        Skip to the charts
      </a>
      <Compare noData={noData} />
      <main id="more" className="mx-auto flex max-w-[84rem] flex-col gap-24 px-4 py-20 sm:px-6 lg:px-10">
        {noData ? null : (
          <>
            <EveryCounty state={state} onState={setState} />
            <StateFacts state={state} />
          </>
        )}
        <Ingredients />
      </main>
      <footer className="on-pink bg-pink">
        <p className="mx-auto max-w-[84rem] px-4 py-8 text-[15px] sm:px-6 lg:px-10">
          An independent project, not run by or affiliated with CDC, CMS, NIH or FDA. It shows group statistics and can&rsquo;t tell you anything about one person&rsquo;s health.
        </p>
      </footer>
    </>
  );
}
