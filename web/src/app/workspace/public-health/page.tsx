"use client";

import { useMemo } from "react";

import { Choropleth } from "@/components/charts/choropleth";
import { RangeDots } from "@/components/charts/simple";
import { TrendChart, type TrendPoint } from "@/components/charts/trend";
import { useCountyProfile, type ProfileRow } from "@/components/data/facts-label";
import { EmptyState, ErrorState, ExportButtons, Figure, LoadingBlock, PageHeader, Section } from "@/components/data/panel";
import { Metric, MetricRow, SourceLabel } from "@/components/data/record";
import { countyStanding, StandingLabel } from "@/components/data/standing-label";
import { DataTable, type Column } from "@/components/data/table";
import { Methodology, Segmented, Select } from "@/components/ui/controls";
import { apiGet } from "@/lib/api";
import { chart } from "@/lib/chart";
import { fmtNum, fmtPct, fmtPp, median } from "@/lib/format";
import { placeName, STATES, unpublishedStates } from "@/lib/geo";
import { useGeo } from "@/lib/geo-context";
import type { CdiValue, CountyValue, GeoJson, PlacesMeasure } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { useQueryParam } from "@/lib/use-query-param";

const VT = [
  { value: "AgeAdjPrv", label: "Age-adjusted", hint: "Use this to compare places. It removes differences in how old each population is." },
  { value: "CrdPrv", label: "Actual share", hint: "The estimated share of adults affected, whatever their age" },
];
const CDI_VT: Record<string, string> = { AgeAdjPrv: "AGEADJPREV", CrdPrv: "CRDPREV" };
const FIPS_TO_ABBR = new Map(STATES.map((s) => [s.fips, s.abbr]));

export default function PublicHealthPage() {
  const { geo, geoLabel, isNational } = useGeo();
  const [measureParam, setMeasure] = useQueryParam("measure", "DIABETES");
  const measureId = measureParam.toUpperCase();
  const [vt, setVt] = useQueryParam("estimate", "AgeAdjPrv", ["AgeAdjPrv", "CrdPrv"]);
  const [countyFips, setCountyFips] = useQueryParam("county", "");

  const measures = useApi<PlacesMeasure[]>("places/measures", (s) => apiGet("/api/places/measures", undefined, s));
  const measure = measures.data?.data.find((m) => m.measure_id === measureId);
  const cdiId = measure?.cdi_question_id ?? null;

  const cdi = useApi<CdiValue[]>(cdiId ? `cdi:${cdiId}:${vt}` : null, (s) => apiGet("/api/cdi/values", { question_id: cdiId ?? "", value_type: CDI_VT[vt] }, s));
  const counties = useApi<CountyValue[]>(`places:${measureId}:${vt}:${geo}`, (s) =>
    apiGet("/api/places/counties", { measure_id: measureId, value_type: vt, geo: isNational ? undefined : geo }, s),
  );
  const statesGeo = useApi<GeoJson>("geo:states", (s) => apiGet("/api/geo/national/states", undefined, s));
  const countyGeo = useApi<GeoJson>(`geo:counties:${geo}`, (s) => apiGet(isNational ? "/api/geo/national/counties" : `/api/geo/counties/${geo}`, undefined, s));
  const selectedCounty = !isNational ? (counties.data?.data.some((c) => c.county_fips === countyFips) ? countyFips : (counties.data?.data[0]?.county_fips ?? null)) : null;
  const profile = useCountyProfile(selectedCounty, vt);
  const otherVt = VT.find((o) => o.value !== vt);
  const otherProfile = useCountyProfile(selectedCounty, otherVt?.value ?? vt);
  const everyCounty = useApi<CountyValue[]>(isNational ? null : `places:${measureId}:${vt}:US`, (s) => apiGet("/api/places/counties", { measure_id: measureId, value_type: vt }, s));
  const selectedName = counties.data?.data.find((c) => c.county_fips === selectedCounty)?.county_name;

  const measureOptions = useMemo(
    () => (measures.data?.data ?? []).map((m) => ({ value: m.measure_id, label: m.short_name, group: m.category })),
    [measures.data],
  );

  /* ---------------- state comparison (CDI) */
  const cdiRows = useMemo(() => cdi.data?.data ?? [], [cdi.data]);
  const latestYear = cdiRows.filter((r) => r.value != null).reduce((y, r) => Math.max(y, r.year_start), 0);
  const latest = cdiRows.filter((r) => r.year_start === latestYear && r.value != null);
  const stateRows = latest.filter((r) => r.location_abbr !== "US" && FIPS_TO_ABBR.has(STATES.find((s) => s.abbr === r.location_abbr)?.fips ?? ""));
  const usRow = latest.find((r) => r.location_abbr === "US");
  const focusRow = latest.find((r) => r.location_abbr === geo);
  const shownRow = isNational ? usRow : focusRow;
  const rank = focusRow ? 1 + stateRows.filter((r) => (r.value ?? 0) > (focusRow.value ?? 0)).length : null;
  const stateValues = new Map(stateRows.map((r) => [STATES.find((s) => s.abbr === r.location_abbr)?.fips ?? r.location_abbr, r.value]));
  const trend: TrendPoint[] = useMemo(() => {
    const years = Array.from(new Set(cdiRows.map((r) => r.year_start))).sort();
    const loc = isNational ? "US" : geo;
    return years.map((year) => {
      const f = cdiRows.find((r) => r.year_start === year && r.location_abbr === loc);
      const u = cdiRows.find((r) => r.year_start === year && r.location_abbr === "US");
      return {
        year,
        focus: f?.value ?? null,
        focusBand: f?.low_ci != null && f.high_ci != null ? [f.low_ci, f.high_ci] : null,
        reference: isNational ? null : (u?.value ?? null),
        referenceBand: !isNational && u?.low_ci != null && u.high_ci != null ? [u.low_ci, u.high_ci] : null,
      };
    });
  }, [cdiRows, geo, isNational]);

  /* ---------------- counties (PLACES) */
  const countyRows = (counties.data?.data ?? []).filter((c) => c.value != null);
  const countyValues = useMemo(() => new Map((counties.data?.data ?? []).map((c) => [c.county_fips, c.value])), [counties.data]);
  const sortedCounties = [...countyRows].sort((a, b) => (b.value ?? 0) - (a.value ?? 0));
  const extremes = sortedCounties.length > 20 ? [...sortedCounties.slice(0, 10), ...sortedCounties.slice(-10)] : sortedCounties;
  const summary = counties.data?.meta.summary as { year?: number; us_modeled?: number | null; missing?: number } | undefined;
  const vtLabel = vt === "AgeAdjPrv" ? "age-adjusted" : "actual share";
  const range = (r?: { low_ci: number | null; high_ci: number | null }) => (r?.low_ci != null ? `${fmtPct(r.low_ci)} to ${fmtPct(r.high_ci)}` : "—");
  const countyColumns: Column<CountyValue>[] = [
    { key: "county_name", header: "County", render: (r) => placeName(r.county_fips, r.county_name) },
    { key: "state_abbr", header: "State" },
    { key: "value", header: `${measure?.short_name ?? "Value"} (%)`, numeric: true, render: (r) => fmtPct(r.value) },
    { key: "ci", header: "Likely range (95% CI)", value: (r) => r.low_ci, render: range },
    { key: "total_population", header: "Population", numeric: true, render: (r) => fmtNum(r.total_population) },
    { key: "county_fips", header: "County code (FIPS)" },
  ];

  if (measures.error) return <ErrorState error={measures.error} onRetry={measures.reload} />;

  const selectedRow = countyRows.find((c) => c.county_fips === selectedCounty);
  const otherRow = otherProfile.data?.data.find((r) => r.measure_id === measureId);
  const countySelect = (
    <Select
      label="County"
      hideLabel
      value={selectedCounty ?? ""}
      onChange={setCountyFips}
      options={[...(counties.data?.data ?? [])].sort((a, b) => a.county_name.localeCompare(b.county_name)).map((c) => ({ value: c.county_fips, label: placeName(c.county_fips, c.county_name) }))}
      className="w-60"
    />
  );

  const stateSection = (
    <Section
      title="How states compare"
      description={cdiId && latestYear ? `Survey results for ${latestYear}, ${vtLabel}.` : undefined}
    >
      {!cdiId ? (
        <EmptyState title="CDC doesn’t publish state figures for this measure">
          The county estimates below use a definition that CDC’s state survey doesn’t report.
        </EmptyState>
      ) : cdi.error ? (
        <ErrorState error={cdi.error} onRetry={cdi.reload} />
      ) : cdi.loading ? (
        <LoadingBlock rows={4} />
      ) : (
        <>
          <MetricRow>
            <Metric
              label={`${geoLabel}, ${latestYear}`}
              value={fmtPct(shownRow?.value)}
              emphasis
              whisker={
                shownRow?.value != null && shownRow.low_ci != null && shownRow.high_ci != null
                  ? {
                      value: shownRow.value,
                      low: shownRow.low_ci,
                      high: shownRow.high_ci,
                      domain: [Math.min(...stateRows.map((r) => r.low_ci ?? r.value ?? 0)), Math.max(...stateRows.map((r) => r.high_ci ?? r.value ?? 0))],
                    }
                  : undefined
              }
              detail={shownRow ? `Likely between ${fmtPct(shownRow.low_ci)} and ${fmtPct(shownRow.high_ci)}` : "CDC published no figure for this year"}
            />
            <Metric label="United States" value={fmtPct(usRow?.value)} detail="From the same survey" />
            <Metric label="Rank among states" value={rank ? `${rank} of ${stateRows.length}` : "—"} detail="1 is the highest rate. States close together may be tied in reality." />
            <Metric
              label="Lowest to highest state"
              value={stateRows.length ? `${fmtPct(Math.min(...stateRows.map((r) => r.value as number)))} to ${fmtPct(Math.max(...stateRows.map((r) => r.value as number)))}` : "—"}
              detail={`${stateRows.length} states with figures, counting D.C.`}
            />
          </MetricRow>
          <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            <Figure
              title={`${measure?.short_name ?? ""} by state, ${latestYear}`}
              subtitle={cdiRows[0]?.question}
              sources={cdi.data?.meta.sources}
              table={{
                columns: [
                  { key: "location_name", header: "State" },
                  { key: "value", header: "Rate", numeric: true, render: (r: CdiValue) => fmtPct(r.value) },
                  { key: "ci", header: "Likely range (95% CI)", value: (r: CdiValue) => r.low_ci, render: range },
                ],
                rows: stateRows,
              }}
            >
              {statesGeo.data ? (
                <Choropleth
                  geojson={statesGeo.data.data}
                  values={stateValues}
                  format={(v) => `${v.toFixed(1)}%`}
                  legendTitle={`${measure?.short_name ?? ""}, %`}
                  label={`Map of ${measure?.short_name} by state`}
                  highlight={isNational ? null : (STATES.find((s) => s.abbr === geo)?.fips ?? null)}
                  height={420}
                />
              ) : statesGeo.error ? (
                <ErrorState error={statesGeo.error} onRetry={statesGeo.reload} />
              ) : (
                <LoadingBlock rows={6} />
              )}
            </Figure>
            <Figure
              title={isNational ? "Year by year" : `${geoLabel} and the country, year by year`}
              note="CDC asks some questions only every other year. Where the shaded ranges overlap, a difference may just be survey noise."
              table={{
                columns: [
                  { key: "year", header: "Year", numeric: true },
                  { key: "focus", header: geoLabel, numeric: true, render: (r: TrendPoint) => fmtPct(r.focus) },
                  { key: "reference", header: "United States", numeric: true, render: (r: TrendPoint) => fmtPct(r.reference) },
                ],
                rows: trend,
              }}
            >
              {trend.some((t) => t.focus != null) ? (
                <TrendChart data={trend} focusLabel={geoLabel} referenceLabel={isNational ? undefined : "United States"} height={330} />
              ) : (
                <EmptyState title={`CDC doesn’t publish a trend for ${geoLabel}`} />
              )}
            </Figure>
          </div>
        </>
      )}
    </Section>
  );

  const countyMetrics = (
    <MetricRow className={counties.refreshing ? "opacity-60" : ""}>
      <Metric label="Counties with estimates" value={fmtNum(countyRows.length)} detail={isNational ? unpublishedStates(countyRows.map((c) => c.state_abbr)) || "Every state is included" : summary?.missing ? `${summary.missing} more not published` : "Every county is included"} />
      <Metric label="Middle county" value={fmtPct(median(countyRows.map((c) => c.value as number)))} detail={summary?.us_modeled != null ? `The country is at ${fmtPct(summary.us_modeled)}` : undefined} />
      <Metric label="Lowest county" value={fmtPct(sortedCounties[sortedCounties.length - 1]?.value)} detail={`${sortedCounties[sortedCounties.length - 1]?.county_name}, ${sortedCounties[sortedCounties.length - 1]?.state_abbr}`} />
      <Metric label="Highest county" value={fmtPct(sortedCounties[0]?.value)} detail={`${sortedCounties[0]?.county_name}, ${sortedCounties[0]?.state_abbr}`} />
    </MetricRow>
  );

  const countyMap = (
    <Figure title={`${measure?.short_name} by county`} subtitle={isNational ? undefined : "Pick a county to see where it stands."} sources={counties.data?.meta.sources} dimmed={counties.refreshing}>
      {countyGeo.data ? (
        <Choropleth
          geojson={countyGeo.data.data}
          values={countyValues}
          format={(v) => `${v.toFixed(1)}%`}
          legendTitle={`${measure?.short_name ?? ""}, %`}
          label={`Map of ${measure?.short_name} by county`}
          highlight={selectedCounty}
          onSelect={isNational ? undefined : (id) => setCountyFips(id)}
          height={isNational ? 440 : 480}
        />
      ) : countyGeo.error ? (
        <ErrorState error={countyGeo.error} onRetry={countyGeo.reload} />
      ) : (
        <LoadingBlock rows={6} />
      )}
    </Figure>
  );

  const extremesFigure = (
    <Figure
      title={sortedCounties.length > 20 ? "The 10 highest and 10 lowest counties" : "Counties, highest to lowest"}
      subtitle="The line shows the likely range."
      table={{ columns: countyColumns, rows: extremes }}
    >
      <RangeDots
        label="Counties ranked by estimate"
        rows={extremes.map((c) => ({ id: c.county_fips, label: isNational ? `${placeName(c.county_fips, c.county_name)}, ${c.state_abbr}` : placeName(c.county_fips, c.county_name), value: c.value as number, low: c.low_ci, high: c.high_ci, emphasis: c.county_fips === selectedCounty }))}
      />
    </Figure>
  );

  const countySection = (
    <Section
      title={isNational ? "How counties compare" : `Counties in ${geoLabel}`}
      description={`CDC’s modeled estimates${summary?.year ? ` for ${summary.year}` : ""}, ${vtLabel}.`}
      actions={
        countyRows.length ? (
          <ExportButtons
            request={() => ({
              filename: `places_${measureId}_${geo}_${vt}`,
              columns: countyColumns.map((c) => ({ key: c.key === "ci" ? "low_ci" : c.key, label: c.header })).concat([{ key: "high_ci", label: "95% CI upper" }]),
              rows: countyRows as unknown as Record<string, unknown>[],
              dataset_keys: ["cdc_places_county"],
              notes: [`PLACES ${vtLabel} prevalence; model-based small-area estimates.`],
            })}
          />
        ) : null
      }
    >
      {counties.error ? (
        <ErrorState error={counties.error} onRetry={counties.reload} />
      ) : counties.loading ? (
        <LoadingBlock rows={5} />
      ) : !countyRows.length ? (
        <EmptyState title={`CDC published no county estimates for ${geoLabel}`}>Try another measure, or pick a different state in the top bar.</EmptyState>
      ) : (
        <>
          {isNational ? (
            <>
              {countyMetrics}
              <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
                {countyMap}
                {extremesFigure}
              </div>
            </>
          ) : (
            <>
              <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] xl:grid-cols-[minmax(0,1fr)_24rem]">
                {countyMap}
                <div className="flex flex-col gap-4">
                  {countySelect}
                  {selectedRow ? (
                    <StandingLabel
                      place={`${placeName(selectedRow.county_fips, selectedRow.county_name)}, ${geo}`}
                      measure={measure?.short_name ?? ""}
                      stateName={geoLabel}
                      county={selectedRow}
                      usValue={summary?.us_modeled ?? null}
                      estimate={VT.find((o) => o.value === vt)?.label ?? ""}
                      other={otherRow && otherVt ? { label: otherVt.label, value: otherRow.value, us: otherRow.us_value } : null}
                      inState={countyStanding(selectedRow.county_fips, countyRows)}
                      inCountry={countyStanding(selectedRow.county_fips, everyCounty.data?.data ?? [])}
                    />
                  ) : (
                    <p className="text-sm">CDC published no estimate for this county.</p>
                  )}
                </div>
              </div>
              <div className="mt-6">{countyMetrics}</div>
              <div className="mt-6">{extremesFigure}</div>
            </>
          )}
          <div className="mt-6">
            <DataTable caption={`All county estimates for ${measure?.short_name}`} columns={countyColumns} rows={countyRows} rowKey={(r) => r.county_fips} initialSort={{ key: "value", dir: "desc" }} pageSize={15} onRowSelect={isNational ? undefined : (r) => setCountyFips(r.county_fips)} />
          </div>
        </>
      )}
    </Section>
  );

  return (
    <>
      <PageHeader
        title={measure ? measure.short_name : "Public health"}
        lede={
          measure
            ? `${measure.measure}. State figures come from CDC’s yearly phone survey. County figures are CDC’s modeled estimates for ${measure.year}.`
            : "How common diseases and health risks are among U.S. adults."
        }
        actions={
          <>
            <Select label="Measure" value={measureId} onChange={setMeasure} options={measureOptions} className="w-64" disabled={!measureOptions.length} />
            <Segmented label="Estimate" value={vt} onChange={setVt} options={VT} />
          </>
        }
      />

      {/* With a state chosen, its counties are the reason for the visit, so they come first. */}
      {isNational ? stateSection : null}
      {countySection}

      {!isNational && selectedCounty ? (
        <Section
          title={selectedName ? `${placeName(selectedCounty, selectedName)}, ${geo}: every measure` : "Every measure"}
          description={`How one county compares with the middle ${geoLabel} county and with the country.`}
          actions={countySelect}
        >
          {profile.loading ? <LoadingBlock rows={6} /> : profile.error ? <ErrorState error={profile.error} onRetry={profile.reload} /> : <ProfileTable rows={profile.data?.data ?? []} state={geoLabel} />}
          <SourceLabel sources={profile.data?.meta.sources} note={`The last column is the gap to the middle ${geoLabel} county, in percentage points.`} />
        </Section>
      ) : null}

      {isNational ? null : stateSection}

      <Section title="About these numbers">
        <Methodology title="Survey figures and modeled figures">
          <p>
            <strong>State figures</strong> come from the Behavioral Risk Factor Surveillance System, a phone survey CDC runs with every state. They work for comparing states and following change over time.
          </p>
          <p>
            <strong>County figures</strong> come from CDC PLACES. Too few people are surveyed in most counties to report directly, so CDC estimates each county from the survey and Census data. CDC advises against using them to track change in a county.
          </p>
          <p>Age-adjusted rates let you compare a county of retirees with a college town. The actual share tells you how many adults are affected.</p>
        </Methodology>
        <Methodology title="Counties with no figure">
          <p>CDC leaves some counties out. The maps show those in gray, and nothing is filled in for them. Boundaries come from the Census Bureau.</p>
        </Methodology>
      </Section>
    </>
  );
}

function ProfileTable({ rows, state }: { rows: ProfileRow[]; state: string }) {
  const valid = rows.filter((r) => r.value != null);
  if (!valid.length) return <EmptyState title="CDC published nothing for this county" />;
  const lo = Math.min(...valid.flatMap((r) => [r.value ?? 0, r.state_median ?? r.value ?? 0, r.us_value ?? r.value ?? 0]));
  const hi = Math.max(...valid.flatMap((r) => [r.value ?? 0, r.state_median ?? r.value ?? 0, r.us_value ?? r.value ?? 0]));
  const pct = (v: number) => `${((v - lo) / (hi - lo || 1)) * 100}%`;
  const categories = Array.from(new Set(valid.map((r) => r.category)));
  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-4 text-caption text-text-muted" aria-hidden>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-full" style={{ background: chart.focus }} /> This county</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-full border-2" style={{ borderColor: chart.reference }} /> Middle {state} county</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-[2px]" style={{ background: chart.reference }} /> United States</span>
      </div>
      <table className="w-full table-fixed text-caption">
        <colgroup>
          <col className="w-40 sm:w-56" />
          <col />
          <col className="w-16" />
          <col className="w-[4.5rem]" />
        </colgroup>
        <caption className="sr-only">Every measure for this county</caption>
        <thead className="sr-only">
          <tr>
            <th scope="col">Measure</th>
            <th scope="col">Comparison</th>
            <th scope="col">County</th>
            <th scope="col">Gap to the middle county in the state</th>
          </tr>
        </thead>
        {categories.map((cat) => (
          <tbody key={cat}>
            <tr>
              <th colSpan={4} scope="colgroup" className="border-t-[6px] border-ink pt-1.5 pb-1 text-left text-[17px] font-black">
                {cat}
              </th>
            </tr>
            {valid
              .filter((r) => r.category === cat)
              .map((r) => (
                <tr key={r.measure_id} className="border-t border-rule">
                  <th scope="row" className="truncate py-1.5 pr-3 text-left font-bold" title={r.short_name}>{r.short_name}</th>
                  <td className="relative h-6 w-full px-2" aria-hidden>
                    <span className="absolute top-1/2 h-px w-[calc(100%-1rem)] -translate-y-1/2 bg-grid" />
                    {r.us_value != null ? <span className="absolute top-1 h-4 w-[2px]" style={{ left: `calc(${pct(r.us_value)} * 0.98)`, background: chart.reference }} /> : null}
                    {r.state_median != null ? <span className="absolute top-1/2 size-2.5 -translate-y-1/2 rounded-full border-2 bg-page" style={{ left: `calc(${pct(r.state_median)} * 0.98)`, borderColor: chart.reference }} /> : null}
                    <span className="absolute top-1/2 size-2.5 -translate-y-1/2 rounded-full" style={{ left: `calc(${pct(r.value as number)} * 0.98)`, background: chart.focus }} />
                  </td>
                  <td className="tabular text-right font-black whitespace-nowrap">{fmtPct(r.value)}</td>
                  <td className="tabular text-right whitespace-nowrap text-text-muted">{r.state_median != null ? fmtPp((r.value as number) - r.state_median) : "—"}</td>
                </tr>
              ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}
