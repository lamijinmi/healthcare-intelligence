"use client";

import Link from "next/link";
import { useMemo } from "react";

import { CountyBarcode } from "@/components/charts/barcode";
import { TrendChart, type TrendPoint } from "@/components/charts/trend";
import { FactsLabel } from "@/components/data/facts-label";
import { EmptyState, ErrorState, Figure, LoadingBlock, PageHeader } from "@/components/data/panel";
import { apiGet } from "@/lib/api";
import { fmtMoney, fmtNum, fmtPct, median } from "@/lib/format";
import { placeName, unpublishedStates } from "@/lib/geo";
import { useGeo, withGeo } from "@/lib/geo-context";
import type { CountyValue, Overview } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function OverviewPage() {
  const { geo, geoLabel, isNational } = useGeo();
  const overview = useApi<Overview>(`overview:${geo}`, (s) => apiGet("/api/overview", { geo }, s));
  const counties = useApi<CountyValue[]>("places:DIABETES:CrdPrv:US", (s) => apiGet("/api/places/counties", { measure_id: "DIABETES", value_type: "CrdPrv" }, s));
  const o = overview.data?.data;
  const d = o?.diabetes;

  const trend: TrendPoint[] = useMemo(() => {
    const series = d?.series ?? [];
    return Array.from(new Set(series.map((r) => r.year_start)))
      .sort()
      .map((year) => {
        const f = series.find((r) => r.year_start === year && r.location_abbr === (isNational ? "US" : geo));
        const u = series.find((r) => r.year_start === year && r.location_abbr === "US");
        return {
          year,
          focus: f?.value ?? null,
          focusBand: f ? [f.low_ci, f.high_ci] : null,
          reference: isNational ? null : (u?.value ?? null),
          referenceBand: isNational || !u ? null : [u.low_ci, u.high_ci],
        };
      });
  }, [d, geo, isNational]);

  const rows = useMemo(
    () => (counties.data?.data ?? []).filter((c) => c.value != null).map((c) => ({ id: c.county_fips, label: placeName(c.county_fips, c.county_name), group: c.state_abbr, value: c.value as number })),
    [counties.data],
  );
  const mine = useMemo(() => rows.filter((r) => isNational || r.group === geo).sort((a, b) => a.value - b.value), [rows, geo, isNational]);
  const usModeled = (counties.data?.meta.summary as { us_modeled?: number | null } | undefined)?.us_modeled;
  const [lowest, highest] = [mine[0], mine[mine.length - 1]];
  const county = (r: typeof lowest) => (r ? `${fmtPct(r.value)} (${r.label}${isNational ? `, ${r.group}` : ""})` : counties.loading ? "…" : "not published");
  const ofUs = (v?: number | null, us?: number | null) => (v != null && us && !isNational ? (v / us) * 100 : null);

  if (overview.error) return <ErrorState error={overview.error} onRetry={overview.reload} />;

  return (
    <>
      <PageHeader
        title={geoLabel}
        lede={
          d?.value == null
            ? undefined
            : isNational
              ? `${fmtPct(d.value)} of U.S. adults had diagnosed diabetes in ${d.year}.`
              : `${fmtPct(d.value)} of adults in ${geoLabel} had diagnosed diabetes in ${d.year}. The national figure was ${fmtPct(d.us)}.`
        }
      />
      <div className="mt-8 grid gap-10 xl:grid-cols-[24rem_minmax(0,1fr)]">
        {!o ? (
          <LoadingBlock rows={10} />
        ) : (
          <FactsLabel
            place={geoLabel}
            detail={mine.length ? `${fmtNum(mine.length)} counties with estimates` : undefined}
            headline={{ intro: "Adults with diagnosed", label: "Diabetes", value: fmtPct(d?.value) }}
            rows={[
              { label: "Highest county", value: county(highest), ofUs: ofUs(highest?.value, usModeled) },
              { label: "Lowest county", value: county(lowest), ofUs: ofUs(lowest?.value, usModeled) },
              { label: "Medicare spending per person", value: fmtMoney(o.spending?.std_per_capita), ofUs: ofUs(o.spending?.std_per_capita, o.spending?.us_std_per_capita) },
              { label: "Hospitals with a star rating", value: `${fmtNum(o.hospitals.rated)} of ${fmtNum(o.hospitals.total)}` },
              { label: "Average rating", value: o.hospitals.mean_rating != null ? `${o.hospitals.mean_rating.toFixed(1)} of 5 stars` : "none rated" },
            ]}
          >
            <p>
              * 100% means the same as the country.
              {d?.low_ci != null ? ` The state diabetes rate comes from a survey and is likely between ${fmtPct(d.low_ci)} and ${fmtPct(d.high_ci)}.` : ""} County rates are modeled. None are adjusted for age, so places with older residents tend to run higher.{" "}
              <Link href={withGeo("/workspace/public-health", geo)} className="underline underline-offset-2 hover:text-accent">
                Public health
              </Link>{" "}
              has age-adjusted rates.
              {o.spending ? ` Medicare spending is for ${o.spending.year}, adjusts for local prices, and leaves out Medicare Advantage.` : ""}
            </p>
          </FactsLabel>
        )}
        <div className="flex min-w-0 flex-col gap-10">
          <Figure
            title={isNational ? "Adults with diabetes, year by year" : `Diabetes in ${geoLabel} and the country, year by year`}
            sources={overview.data?.meta.sources?.filter((s) => s.key === "cdc_cdi_state")}
            note="Where the shaded ranges overlap, a difference may just be survey noise. These rates aren’t adjusted for age, so an aging population raises them."
            table={{
              columns: [
                { key: "year", header: "Year", numeric: true },
                { key: "focus", header: geoLabel, numeric: true, render: (r: TrendPoint) => fmtPct(r.focus) },
                { key: "ci", header: "Likely range", render: (r: TrendPoint) => (r.focusBand ? `${fmtPct(r.focusBand[0])} to ${fmtPct(r.focusBand[1])}` : "—") },
                ...(isNational ? [] : [{ key: "reference", header: "United States", numeric: true, render: (r: TrendPoint) => fmtPct(r.reference) }]),
              ],
              rows: trend,
            }}
          >
            {overview.loading ? (
              <LoadingBlock rows={4} />
            ) : trend.length ? (
              <TrendChart data={trend} focusLabel={geoLabel} referenceLabel={isNational ? undefined : "United States"} height={260} />
            ) : (
              <EmptyState title={`CDC doesn’t publish a diabetes trend for ${geoLabel}`} />
            )}
          </Figure>
          <Figure
            title="U.S. counties, from lowest to highest"
            subtitle={isNational ? "Share of adults with diabetes" : `Share of adults with diabetes. ${geoLabel} counties are the tall pink lines.`}
            sources={counties.data?.meta.sources}
            note={
              rows.length
                ? [
                    `${fmtNum(rows.length)} counties.`,
                    unpublishedStates(rows.map((r) => r.group)),
                    !isNational && mine.length ? `The middle county in ${geoLabel} is at ${fmtPct(median(mine.map((r) => r.value)))}. Across all of these counties it is ${fmtPct(median(rows.map((r) => r.value)))}.` : "",
                  ].join(" ")
                : undefined
            }
          >
            {counties.error ? (
              <ErrorState error={counties.error} onRetry={counties.reload} />
            ) : counties.loading ? (
              <LoadingBlock rows={3} />
            ) : (
              <CountyBarcode rows={rows} focusGroup={isNational ? null : geo} reference={usModeled != null ? { value: usModeled, label: `U.S. ${fmtPct(usModeled)}` } : null} height={180} label="Diabetes by county" />
            )}
          </Figure>
        </div>
      </div>
    </>
  );
}
