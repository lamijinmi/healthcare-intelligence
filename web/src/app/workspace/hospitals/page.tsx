"use client";

import { Search } from "lucide-react";
import { useMemo, useState } from "react";

import { Choropleth } from "@/components/charts/choropleth";
import { BarList } from "@/components/charts/simple";
import { ScatterPlot, ShareHistogram } from "@/components/charts/stats";
import { TrendChart } from "@/components/charts/trend";
import { EmptyState, ErrorState, ExportButtons, Figure, LoadingBlock, PageHeader, Section } from "@/components/data/panel";
import { Metric, MetricRow, SourceLabel, StatusBadge } from "@/components/data/record";
import { DataTable, type Column } from "@/components/data/table";
import { Methodology, Segmented, Select, Sheet, TabList, TabPanel, Tabs, TextField } from "@/components/ui/controls";
import { apiGet } from "@/lib/api";
import { chart, statusTone } from "@/lib/chart";
import { fmtDate, fmtMoney, fmtNum, fmtPct, fmtPp, fmtRelative, median } from "@/lib/format";
import { STATES } from "@/lib/geo";
import { useGeo } from "@/lib/geo-context";
import type { GeoJson, Hospital, HospitalMeasure, MeasureCatalogItem, SpendingRow } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { useQueryParam } from "@/lib/use-query-param";

const ALL = "__all";
/** Ownership groups with fewer rated hospitals than this are de-emphasized. */
const SMALL_GROUP = 5;
const DEFAULT_MEASURE = "MORT_30_HF";

function Stars({ rating }: { rating: number | null }) {
  if (rating == null) return <span className="text-text-muted">Not rated</span>;
  return (
    <span role="img" className="whitespace-nowrap" aria-label={`${rating} of 5 stars`}>
      <span className="text-accent">{"★".repeat(rating)}</span>
      <span className="text-grid">{"★".repeat(5 - rating)}</span>
    </span>
  );
}

function Comparison({ value }: { value: string | null }) {
  if (!value) return <span className="text-text-muted">Not reported</span>;
  const tone = statusTone[value];
  if (!tone || tone === "missing") return <span className="text-text-muted">{value}</span>;
  return <StatusBadge tone={tone}>{value.replace(" the National", " national").replace(" Than", " than")}</StatusBadge>;
}

const VIEWS = ["hospitals", "quality", "spending", "utilization"] as const;

export default function HospitalsPage() {
  const [tab, setTab] = useQueryParam("view", "hospitals", VIEWS);
  return (
    <>
      <PageHeader
        title="Hospitals and Medicare"
        lede="How Medicare rates each hospital, what it pays for care, and how often people are admitted."
      />
      <Tabs value={tab} onValueChange={setTab} className="mt-6">
        <TabList
          label="Hospital and Medicare views"
          tabs={[
            { value: "hospitals", label: "Hospitals" },
            { value: "quality", label: "Quality measures" },
            { value: "spending", label: "Medicare spending" },
            { value: "utilization", label: "Hospital stays" },
          ]}
        />
        <TabPanel value="hospitals">
          <HospitalsTab />
        </TabPanel>
        <TabPanel value="quality">
          <QualityTab />
        </TabPanel>
        <TabPanel value="spending">
          <SpendingTab />
        </TabPanel>
        <TabPanel value="utilization">
          <UtilizationTab />
        </TabPanel>
      </Tabs>
    </>
  );
}

/* ====================================================================== Hospitals */

function useHospitals() {
  const { geo, isNational } = useGeo();
  return useApi<Hospital[]>(`hospitals:${geo}`, (s) => apiGet("/api/cms/hospitals", { geo: isNational ? undefined : geo }, s));
}

function HospitalsTab() {
  const { geoLabel, isNational } = useGeo();
  const hospitals = useHospitals();
  const [type, setType] = useState("Acute Care Hospitals");
  const [owner, setOwner] = useState(ALL);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Hospital | null>(null);

  const all = useMemo(() => hospitals.data?.data ?? [], [hospitals.data]);
  const types = useMemo(() => Array.from(new Set(all.map((h) => h.hospital_type).filter(Boolean))).sort() as string[], [all]);
  const owners = useMemo(() => Array.from(new Set(all.map((h) => h.ownership).filter(Boolean))).sort() as string[], [all]);
  const q = query.trim().toLowerCase();
  const rows = all.filter(
    (h) =>
      (type === ALL || h.hospital_type === type) &&
      (owner === ALL || h.ownership === owner) &&
      (!q || h.facility_name.toLowerCase().includes(q) || (h.city ?? "").toLowerCase().includes(q)),
  );
  const rated = rows.filter((h) => h.overall_rating != null);
  const starRows = [1, 2, 3, 4, 5].map((s) => ({ id: String(s), label: `${s} star${s > 1 ? "s" : ""}`, value: rated.filter((h) => h.overall_rating === s).length }));
  starRows.push({ id: "nr", label: "Not rated", value: rows.length - rated.length });
  const byOwner = owners
    .map((o) => {
      const r = rated.filter((h) => h.ownership === o);
      const value = r.length ? r.reduce((a, h) => a + (h.overall_rating ?? 0), 0) / r.length : 0;
      return { id: o, label: o, value, annotation: `${r.length} rated`, n: r.length, color: r.length < SMALL_GROUP ? chart.context : chart.focus };
    })
    .filter((r) => r.n > 0)
    .sort((a, b) => Number(b.n >= SMALL_GROUP) - Number(a.n >= SMALL_GROUP) || b.value - a.value);

  const columns: Column<Hospital>[] = [
    { key: "facility_name", header: "Hospital" },
    { key: "city", header: "City" },
    ...(isNational ? [{ key: "state", header: "State" }] : []),
    // A filtered type is the same on every row, so the column only costs width.
    ...(type === ALL ? [{ key: "hospital_type", header: "Type" }] : []),
    { key: "ownership", header: "Ownership" },
    { key: "overall_rating", header: "Rating", render: (h: Hospital) => <Stars rating={h.overall_rating} /> },
    { key: "total_discharges", header: "Medicare stays", numeric: true, render: (h: Hospital) => fmtNum(h.total_discharges) },
  ];

  if (hospitals.error) return <ErrorState error={hospitals.error} onRetry={hospitals.reload} />;
  if (hospitals.loading) return <LoadingBlock rows={6} />;

  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        <Select label="Hospital type" value={type} onChange={setType} options={[{ value: ALL, label: "All types" }, ...types.map((t) => ({ value: t, label: t }))]} className="w-56" />
        <Select label="Ownership" value={owner} onChange={setOwner} options={[{ value: ALL, label: "All ownership" }, ...owners.map((o) => ({ value: o, label: o }))]} className="w-64" />
        <TextField label="Name or city" value={query} onChange={(v) => setQuery(v.slice(0, 80))} placeholder="Grady, Macon" icon={<Search className="size-4 text-text-muted" aria-hidden />} className="w-64" />
      </div>

      <MetricRow className="mt-5">
        <Metric label="Hospitals" value={fmtNum(rows.length)} detail={`of ${fmtNum(all.length)} registered with Medicare in ${geoLabel}`} />
        <Metric label="With a star rating" value={fmtNum(rated.length)} detail="The rest reported too few measures for a rating" />
        <Metric label="Average rating" value={rated.length ? `${(rated.reduce((a, h) => a + (h.overall_rating ?? 0), 0) / rated.length).toFixed(2)}` : "—"} detail="Out of 5, counting rated hospitals equally" />
        <Metric label="With an emergency department" value={fmtNum(rows.filter((h) => h.has_emergency_dept).length)} detail="CMS lists one, or the hospital reports emergency wait times to CMS" />
      </MetricRow>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Figure title="How many hospitals get each rating" sources={hospitals.data?.meta.sources?.slice(0, 1)} note="CMS combines several years of quality measures into one rating.">
          <BarList label="Hospitals by star rating" rows={starRows.map((r) => ({ ...r, color: r.id === "nr" ? chart.context : chart.focus }))} />
        </Figure>
        <Figure
          title="Average rating by owner"
          sources={hospitals.data?.meta.sources?.slice(0, 1)}
          note={`Gray means fewer than ${SMALL_GROUP} rated hospitals, so one hospital can swing the average.`}
        >
          {byOwner.length ? <BarList label="Average rating by owner" rows={byOwner} max={5} format={(v) => v.toFixed(2)} /> : <EmptyState title="No rated hospitals match" />}
        </Figure>
      </div>

      <Section
        title="Every hospital"
        description="Open a hospital to see its quality scores and Medicare patients."
        actions={
          <ExportButtons
            request={() => ({
              filename: "hospitals",
              columns: [
                { key: "facility_id", label: "CCN" },
                { key: "facility_name", label: "Hospital" },
                { key: "city", label: "City" },
                { key: "state", label: "State" },
                { key: "hospital_type", label: "Type" },
                { key: "ownership", label: "Ownership" },
                { key: "overall_rating", label: "Overall rating" },
                { key: "total_discharges", label: "Medicare inpatient discharges" },
              ],
              rows: rows as unknown as Record<string, unknown>[],
              dataset_keys: ["cms_hospital_general", "cms_inpatient_provider"],
            })}
          />
        }
      >
        <DataTable caption="Hospitals" columns={columns} rows={rows} rowKey={(h) => h.facility_id} onRowSelect={setSelected} initialSort={{ key: "facility_name", dir: "asc" }} />
      </Section>
      <HospitalSheet hospital={selected} onClose={() => setSelected(null)} />
    </>
  );
}

function HospitalSheet({ hospital, onClose }: { hospital: Hospital | null; onClose: () => void }) {
  const measures = useApi<HospitalMeasure[]>(hospital ? `hm:${hospital.facility_id}` : null, (s) => apiGet(`/api/cms/hospitals/${hospital?.facility_id}/measures`, undefined, s));
  const h = hospital;
  const perDischarge = h && h.total_discharges ? (h.total_medicare_payment ?? 0) / h.total_discharges : null;
  return (
    <Sheet open={!!h} onOpenChange={(o) => !o && onClose()} title={h?.facility_name ?? ""} description={h ? `${h.address ?? ""}, ${h.city ?? ""}, ${h.state} ${h.zip_code ?? ""} (CMS number ${h.facility_id})` : undefined} width="max-w-3xl">
      {h ? (
        <>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-caption text-text-muted">Overall rating</dt>
              <dd className="mt-0.5 text-lg"><Stars rating={h.overall_rating} /></dd>
            </div>
            <div>
              <dt className="text-caption text-text-muted">Type</dt>
              <dd className="mt-0.5 text-text">{h.hospital_type}</dd>
            </div>
            <div>
              <dt className="text-caption text-text-muted">Ownership</dt>
              <dd className="mt-0.5 text-text">{h.ownership}</dd>
            </div>
            <div>
              <dt className="text-caption text-text-muted">Emergency department</dt>
              <dd className="mt-0.5 text-text">{h.has_emergency_dept ? "Yes" : "None listed"}
                {h.has_emergency_dept && h.emergency_services !== "Yes" ? <span className="block text-caption text-text-muted">CMS lists none, but the hospital reports emergency wait times.</span> : null}
              </dd>
            </div>
          </dl>
          {h.total_discharges != null ? (
            <p className="mt-5 border-t border-rule pt-3 text-sm">
              Original Medicare paid for <b className="tabular">{fmtNum(h.total_discharges)}</b> inpatient stays here{h.inpatient_year ? ` in ${h.inpatient_year}` : ""}, about{" "}
              <b className="tabular">{fmtMoney(perDischarge)}</b> each. The patients&rsquo; average risk score was <b className="tabular">{h.bene_avg_risk_score?.toFixed(2) ?? "not reported"}</b>{" "}
              (1.0 is a typical Medicare patient).
            </p>
          ) : null}
          <h3 className="mt-6 mb-3 border-t-[6px] border-ink pt-2 text-xl">Quality measures</h3>
          {measures.loading ? (
            <LoadingBlock rows={6} />
          ) : measures.error ? (
            <ErrorState error={measures.error} onRetry={measures.reload} />
          ) : (
            <>
              <DataTable
                caption="Quality measures for this hospital"
                compact
                pageSize={40}
                rows={measures.data?.data ?? []}
                rowKey={(m) => m.measure_id}
                columns={[
                  {
                    key: "measure_name",
                    header: "Measure",
                    render: (m) => (
                      <>
                        <span className="block text-text">{m.measure_name}</span>
                        {m.unit ? <span className="block text-caption text-text-muted">{m.unit}</span> : null}
                      </>
                    ),
                  },
                  { key: "score", header: "Score", numeric: true, render: (m) => (m.score != null ? m.score.toString() : <span className="text-text-muted">{m.score_text ?? "—"}</span>) },
                  { key: "compared_to_national", header: "Against the U.S.", render: (m) => <Comparison value={m.compared_to_national} /> },
                  { key: "end_date", header: "Measured through", render: (r) => fmtDate(r.end_date) },
                ]}
              />
              <p className="mt-2 text-caption text-text-muted">On all of these, a lower score is better or means lower spending.</p>
              <SourceLabel sources={measures.data?.meta.sources} />
            </>
          )}
        </>
      ) : null}
    </Sheet>
  );
}

/* ====================================================================== Quality */

function QualityTab() {
  const { geo, geoLabel, isNational } = useGeo();
  const catalog = useApi<MeasureCatalogItem[]>("measure-catalog", (s) => apiGet("/api/cms/measures", undefined, s));
  const [measureParam, setMeasureId] = useQueryParam("measure", DEFAULT_MEASURE);
  const known = catalog.data?.data.some((m) => m.measure_id === measureParam);
  const measureId = catalog.data && !known ? DEFAULT_MEASURE : measureParam;
  const dist = useApi<(HospitalMeasure & { facility_id: string; facility_name: string })[]>(`dist:${measureId}:${geo}`, (s) =>
    apiGet(`/api/cms/measures/${encodeURIComponent(measureId)}/distribution`, { geo: isNational ? undefined : geo }, s),
  );
  const datasets = (catalog.data?.meta.datasets ?? {}) as Record<string, string>;
  const options = (catalog.data?.data ?? []).map((m) => ({ value: m.measure_id, label: m.measure_name, group: datasets[m.dataset_id] ?? m.dataset_id }));
  const info = catalog.data?.data.find((m) => m.measure_id === measureId);
  const rows = dist.data?.data ?? [];
  const scores = rows.map((r) => r.score).filter((v): v is number => v != null);
  const meta = dist.data?.meta as { national_scores?: number[]; national_median?: number | null; semantics?: { unit: string; direction: string } } | undefined;
  const comparisons = Object.entries(
    rows.reduce<Record<string, number>>((acc, r) => {
      const k = r.compared_to_national ?? "Not reported";
      acc[k] = (acc[k] ?? 0) + 1;
      return acc;
    }, {}),
  ).sort((a, b) => b[1] - a[1]);

  if (catalog.error) return <ErrorState error={catalog.error} onRetry={catalog.reload} />;
  return (
    <>
      <Select label="Measure" value={measureId} onChange={setMeasureId} options={options} className="max-w-xl" disabled={!options.length} />
      {dist.loading ? (
        <LoadingBlock rows={6} className="mt-6" />
      ) : dist.error ? (
        <ErrorState error={dist.error} onRetry={dist.reload} />
      ) : (
        <>
          <MetricRow className="mt-5">
            <Metric label="Hospitals with a score" value={fmtNum(scores.length)} detail={`of ${fmtNum(rows.length)} listed in ${geoLabel}`} />
            <Metric label={`Middle score in ${geoLabel}`} value={fmtNum(median(scores), 2)} detail="Half the hospitals score lower, half higher" />
            <Metric label="Middle score in the U.S." value={fmtNum(meta?.national_median, 2)} detail={meta?.semantics?.unit} />
            <Metric label="Measured" value={info ? `${fmtDate(info.start_date?.slice(0, 7))} to ${fmtDate(info.end_date?.slice(0, 7))}` : "—"} detail={`CMS measure ${measureId}`} />
          </MetricRow>
          <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            <Figure title={info?.measure_name ?? measureId} subtitle={`Share of hospitals at each score${meta?.semantics?.unit ? ` (${meta.semantics.unit})` : ""}`} sources={dist.data?.meta.sources} note={meta?.semantics?.direction} dimmed={dist.refreshing}>
              <ShareHistogram focus={isNational ? [] : scores} national={meta?.national_scores ?? []} focusLabel={geoLabel} xLabel="Score" nationalMedian={meta?.national_median} />
            </Figure>
            <Figure title="Better or worse than the country?" subtitle="CMS’s own call for each hospital">
              {comparisons.some(([k]) => statusTone[k] && statusTone[k] !== "missing") ? (
                <BarList
                  label="Hospitals by comparison category"
                  rows={comparisons.map(([k, v]) => ({ id: k, label: k, value: v, color: statusTone[k] === "good" ? chart.status.good : statusTone[k] === "critical" ? chart.status.critical : chart.context }))}
                />
              ) : (
                <EmptyState title="CMS doesn’t compare hospitals on this measure">
                  Try a patient safety (PSI) measure, which does carry a comparison.
                </EmptyState>
              )}
            </Figure>
          </div>
          <Section title="Hospitals reporting this measure" description="Click a column heading to sort.">
            <DataTable
              caption="Hospital scores"
              rows={rows}
              rowKey={(r) => r.facility_id}
              initialSort={{ key: "facility_name", dir: "asc" }}
              columns={[
                { key: "facility_name", header: "Hospital" },
                { key: "score", header: "Score", numeric: true, render: (r) => (r.score != null ? String(r.score) : "—") },
                { key: "compared_to_national", header: "Against the U.S.", render: (r) => <Comparison value={r.compared_to_national} /> },
                { key: "denominator", header: "Cases", numeric: true, render: (r) => fmtNum(r.denominator) },
              ]}
            />
          </Section>
        </>
      )}
    </>
  );
}

/* ====================================================================== Spending */

const SERVICES: [string, string][] = [
  ["ip_payment_pc", "Inpatient"],
  ["op_payment_pc", "Outpatient"],
  ["em_payment_pc", "Office visits"],
  ["snf_payment_pc", "Skilled nursing"],
  ["procedures_payment_pc", "Procedures"],
  ["hh_payment_pc", "Home health"],
  ["hospice_payment_pc", "Hospice"],
  ["imaging_payment_pc", "Imaging"],
  ["tests_payment_pc", "Tests"],
  ["dme_payment_pc", "Equipment"],
];

function SpendingTab() {
  const { geo, geoLabel, isNational } = useGeo();
  const years = useApi<number[]>("gv-years", (s) => apiGet("/api/cms/spending/years", undefined, s));
  const latest = years.data?.data[years.data.data.length - 1];
  const [yearSel, setYearSel] = useState<string | null>(null);
  const year = yearSel ? Number(yearSel) : latest;
  const [basis, setBasis] = useState<"std_payment_per_capita" | "payment_per_capita">("std_payment_per_capita");
  const national = useApi<SpendingRow[]>("gv:National", (s) => apiGet("/api/cms/spending", { level: "National" }, s));
  const states = useApi<SpendingRow[]>("gv:State:all", (s) => apiGet("/api/cms/spending", { level: "State" }, s));
  const counties = useApi<SpendingRow[]>(!isNational && year ? `gv:County:${geo}:${year}` : null, (s) => apiGet("/api/cms/spending", { level: "County", geo, year }, s));
  const statesGeo = useApi<GeoJson>("geo:states", (s) => apiGet("/api/geo/national/states", undefined, s));
  const countyGeo = useApi<GeoJson>(!isNational ? `geo:counties:${geo}` : null, (s) => apiGet(`/api/geo/counties/${geo}`, undefined, s));

  const nat = national.data?.data ?? [];
  const focusSeries = isNational ? nat : (states.data?.data ?? []).filter((r) => r.state_abbr === geo);
  const row = focusSeries.find((r) => r.year === year);
  const natRow = nat.find((r) => r.year === year);
  const rel = (k: keyof SpendingRow) => (row && natRow && typeof row[k] === "number" && typeof natRow[k] === "number" && natRow[k] ? ((row[k] as number) / (natRow[k] as number) - 1) * 100 : null);
  const basisLabel = basis === "std_payment_per_capita" ? "Price-adjusted" : "Actual";
  const stateValues = new Map((states.data?.data ?? []).filter((r) => r.year === year).map((r) => [STATES.find((s) => s.abbr === r.state_abbr)?.fips ?? "", r[basis] as number | null]));
  const countyValues = new Map((counties.data?.data ?? []).map((r) => [r.county_fips ?? "", r[basis] as number | null]));

  const failed = [years, national, states].find((q) => q.error);
  if (failed?.error) return <ErrorState error={failed.error} onRetry={failed.reload} />;
  if (!year || national.loading || states.loading) return <LoadingBlock rows={6} />;
  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        <Select label="Year" value={String(year)} onChange={setYearSel} options={[...(years.data?.data ?? [])].reverse().map((y) => ({ value: String(y), label: String(y) }))} className="w-28" />
        <Segmented
          label="Dollars"
          value={basis}
          onChange={(v) => setBasis(v as typeof basis)}
          options={[
            { value: "std_payment_per_capita", label: "Price-adjusted", hint: "Local price differences removed. Use this to compare places." },
            { value: "payment_per_capita", label: "Actual", hint: "What Medicare paid, including local price differences" },
          ]}
        />
      </div>
      <MetricRow className="mt-5">
        <Metric label={`Spending per person, ${year}`} value={fmtMoney(row?.[basis] as number)} detail={isNational ? basisLabel : `${fmtRelative(rel(basis))} against the U.S., ${basisLabel.toLowerCase()}`} emphasis />
        <Metric label="Hospital stays per 1,000 people" value={fmtNum(row?.ip_stays_per_1000)} detail={isNational ? "In Original Medicare" : `${fmtRelative(rel("ip_stays_per_1000"))} against the U.S.`} />
        <Metric label="ER visits per 1,000 people" value={fmtNum(row?.er_visits_per_1000)} detail={isNational ? "In Original Medicare" : `${fmtRelative(rel("er_visits_per_1000"))} against the U.S.`} />
        <Metric
          label="Readmitted after a hospital stay"
          value={fmtPct(row?.readmission_rate != null ? row.readmission_rate * 100 : null)}
          detail={isNational || row?.readmission_rate == null || natRow?.readmission_rate == null ? "Share of stays" : `${fmtPp((row.readmission_rate - natRow.readmission_rate) * 100).replace("pp", "points")} against the U.S.`}
        />
      </MetricRow>
      <SourceLabel sources={national.data?.meta.sources} note="Covers people in Original Medicare with Parts A and B. Medicare Advantage is left out, and its share grows each year. Dollars aren’t adjusted for inflation." />

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Figure title="Spending per person, year by year" subtitle={`${basisLabel} dollars`} table={{ columns: [{ key: "year", header: "Year", numeric: true }, { key: basis, header: geoLabel, numeric: true, render: (r: SpendingRow) => fmtMoney(r[basis] as number) }], rows: focusSeries }}>
          <TrendChart
            data={nat.map((n) => ({ year: n.year, focus: (focusSeries.find((f) => f.year === n.year)?.[basis] as number) ?? null, reference: isNational ? null : (n[basis] as number) }))}
            focusLabel={geoLabel}
            referenceLabel={isNational ? undefined : "United States"}
            format={fmtMoney}
            height={300}
          />
        </Figure>
        <Figure title={`What the money went to in ${year}`} subtitle="Actual dollars per person">
          <PairedBars rows={SERVICES.map(([k, label]) => ({ label, focus: (row?.[k] as number) ?? null, reference: (natRow?.[k] as number) ?? null }))} focusLabel={geoLabel} showReference={!isNational} />
        </Figure>
      </div>

      <div className="mt-6">
        {isNational ? (
          <Figure title={`Spending per person by state, ${year}`} subtitle={`${basisLabel} dollars`} sources={states.data?.meta.sources}>
            {statesGeo.data ? <Choropleth geojson={statesGeo.data.data} values={stateValues} format={fmtMoney} legendTitle="Dollars per person" label="Medicare spending by state" height={460} /> : statesGeo.error ? <ErrorState error={statesGeo.error} onRetry={statesGeo.reload} /> : <LoadingBlock rows={6} />}
          </Figure>
        ) : (
          <Figure title={`Spending per person by county, ${year}`} subtitle={`${basisLabel} dollars, ${geoLabel}`} sources={counties.data?.meta.sources} note="CMS hides counties with very few people in Original Medicare.">
            {countyGeo.data && counties.data ? <Choropleth geojson={countyGeo.data.data} values={countyValues} format={fmtMoney} legendTitle="Dollars per person" label="Medicare spending by county" height={460} /> : counties.error ? <ErrorState error={counties.error} onRetry={counties.reload} /> : countyGeo.error ? <ErrorState error={countyGeo.error} onRetry={countyGeo.reload} /> : <LoadingBlock rows={6} />}
          </Figure>
        )}
      </div>
      <div className="mt-12">
        <Methodology title="What price-adjusted means">
          <p>Medicare pays more for the same care in places where wages are higher, and adds money for teaching hospitals. Price-adjusted spending takes that out, so what remains is mostly how much care people used.</p>
        </Methodology>
      </div>
    </>
  );
}

function PairedBars({ rows, focusLabel, showReference }: { rows: { label: string; focus: number | null; reference: number | null }[]; focusLabel: string; showReference: boolean }) {
  const max = Math.max(1, ...rows.flatMap((r) => [r.focus ?? 0, r.reference ?? 0]));
  return (
    <div>
      <div className="mb-3 flex gap-4 text-caption text-text-muted" aria-hidden>
        <span className="flex items-center gap-1.5"><span className="size-2.5" style={{ background: chart.focus }} />{focusLabel}</span>
        {showReference ? <span className="flex items-center gap-1.5"><span className="size-2.5" style={{ background: chart.context }} />United States</span> : null}
      </div>
      <table className="w-full text-caption">
        <caption className="sr-only">Spending by service, dollars per person</caption>
        <thead className="sr-only">
          <tr>
            <th scope="col">Service</th>
            <th scope="col">Bar</th>
            <th scope="col">{focusLabel}</th>
            {showReference ? <th scope="col">United States</th> : null}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <th scope="row" className="w-32 py-1 pr-3 text-left font-normal text-text">{r.label}</th>
              <td className="py-1">
                <div className="h-2.5" style={{ width: `${((r.focus ?? 0) / max) * 100}%`, background: chart.focus }} />
                {showReference ? <div className="mt-0.5 h-1.5" style={{ width: `${((r.reference ?? 0) / max) * 100}%`, background: chart.context }} /> : null}
              </td>
              <td className="tabular w-20 text-right text-text">{fmtMoney(r.focus)}</td>
              {showReference ? <td className="tabular w-20 text-right text-text-muted">{fmtMoney(r.reference)}</td> : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ====================================================================== Utilization */

function UtilizationTab() {
  const hospitals = useHospitals();
  const { geoLabel } = useGeo();
  const rows = (hospitals.data?.data ?? []).filter((h) => h.total_discharges != null && h.total_discharges > 0);
  const per = (h: Hospital) => (h.total_medicare_payment ?? 0) / (h.total_discharges ?? 1);
  const top = [...rows].sort((a, b) => (b.total_discharges ?? 0) - (a.total_discharges ?? 0)).slice(0, 12);
  if (hospitals.error) return <ErrorState error={hospitals.error} onRetry={hospitals.reload} />;
  if (hospitals.loading) return <LoadingBlock rows={6} />;
  if (!rows.length) return <EmptyState title="No hospital stays are on file here" />;
  const year = rows.find((h) => h.inpatient_year)?.inpatient_year;
  return (
    <>
      <MetricRow>
        <Metric label="Hospitals with Medicare stays" value={fmtNum(rows.length)} />
        <Metric label={`Medicare stays${year ? ` in ${year}` : ""}`} value={fmtNum(rows.reduce((a, h) => a + (h.total_discharges ?? 0), 0))} detail="Original Medicare, Part A" />
        <Metric label="Middle payment per stay" value={fmtMoney(median(rows.map(per)))} detail="Each hospital’s total payment divided by its stays" />
        <Metric label="Middle risk score" value={fmtNum(median(rows.map((h) => h.bene_avg_risk_score ?? Number.NaN)), 2)} detail="1.0 is a typical Medicare patient; higher is sicker" />
      </MetricRow>
      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Figure title="Busiest hospitals" subtitle={`Medicare stays, ${geoLabel}`} sources={hospitals.data?.meta.sources}>
          <BarList label="Hospitals by discharges" rows={top.map((h) => ({ id: h.facility_id, label: h.facility_name, value: h.total_discharges ?? 0 }))} />
        </Figure>
        <Figure title="Do busier hospitals get paid more per stay?" subtitle="Each dot is a hospital. The bottom scale multiplies by ten." note="Payment depends on how sick patients are, local wages and teaching status, so it says little about quality.">
          <ScatterPlot points={rows.map((h) => ({ x: h.total_discharges ?? 1, y: per(h), label: h.facility_name }))} xLabel="Medicare stays" yLabel="Payment per stay" xLog xFormat={(v) => fmtNum(v)} yFormat={fmtMoney} />
        </Figure>
      </div>
    </>
  );
}
