"use client";

import { BookOpen, ExternalLink } from "lucide-react";
import { useState } from "react";

import { BarList } from "@/components/charts/simple";
import { EmptyState, ErrorState, ExportButtons, Figure, LoadingBlock, PageHeader, Section } from "@/components/data/panel";
import { Metric, MetricRow, StatusBadge } from "@/components/data/record";
import { DataTable } from "@/components/data/table";
import { Button } from "@/components/ui/button";
import { Segmented, Sheet } from "@/components/ui/controls";
import { apiGet } from "@/lib/api";
import { chart } from "@/lib/chart";
import { fmtDate, fmtNum, fmtPct } from "@/lib/format";
import type { SourceRecord, SourceUpdates } from "@/lib/types";
import { useApi } from "@/lib/use-api";

interface RunRecord {
  run_id: number;
  dataset_key: string;
  title: string;
  source: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  records_fetched: number | null;
  records_loaded: number | null;
  duplicates_dropped: number | null;
  invalid_dropped: number | null;
  error_message: string | null;
  raw_path: string | null;
}

interface QualityReport {
  missingness: { table: string; column: string; rows: number; missing: number; missing_pct: number }[];
  places_coverage: { state_abbr: string; measures_present: number; measures_total: number; status: string }[];
  ci_violations: number;
  linkage: { name: string; left: string; right: string; left_keys: number; matched: number; match_rate: number; note: string }[];
  unmatched_counties: { state_abbr: string; county_name: string; county_fips: string; year: number }[];
}

const STATUS_TONE = { loaded: "good", failed: "critical", empty: "caution" } as const;
const STATUS_TEXT = { loaded: "Loaded", failed: "Last refresh failed", empty: "Not loaded" } as const;

function seconds(r: RunRecord): number | null {
  const s = r.finished_at ? (new Date(r.finished_at).getTime() - new Date(r.started_at).getTime()) / 1000 : Number.NaN;
  return Number.isFinite(s) ? s : null;
}

export default function SourcesPage() {
  const sources = useApi<SourceRecord[]>("sources", (s) => apiGet("/api/sources", undefined, s));
  const updates = useApi<SourceUpdates>("source-updates", (s) => apiGet("/api/sources/updates", undefined, s));
  const newer = new Set(updates.data?.data.newer);
  const unchecked = (sources.data?.data ?? []).filter((s) => (updates.error ? s.key !== "ctgov_studies" : updates.data?.data.unchecked.includes(s.key)));
  const quality = useApi<QualityReport>("quality", (s) => apiGet("/api/quality", undefined, s));
  const runs = useApi<RunRecord[]>("runs:200", (s) => apiGet("/api/runs", { limit: 200 }, s));
  const [dictionaryFor, setDictionaryFor] = useState<SourceRecord | null>(null);

  const groups = (sources.data?.data ?? []).reduce<Record<string, SourceRecord[]>>((acc, s) => {
    (acc[s.source] ??= []).push(s);
    return acc;
  }, {});

  return (
    <>
      <PageHeader
        title="Sources"
        lede="Where the data comes from, how old it is, and what is missing."
      />

      <Section title="Datasets" description="The trial count adds up every search you have saved.">
        {sources.error ? (
          <ErrorState error={sources.error} onRetry={sources.reload} />
        ) : sources.loading ? (
          <LoadingBlock rows={6} />
        ) : (
          <div className="flex flex-col gap-8">
            {unchecked.length ? <p className="text-sm">Couldn’t check for newer versions of {new Intl.ListFormat("en-US").format(unchecked.map((s) => s.title))}. Reload the page to try again.</p> : null}
            {Object.entries(groups).map(([publisher, items]) => (
              <section key={publisher} aria-labelledby={`pub-${items[0]?.key}`}>
                <h3 id={`pub-${items[0]?.key}`} className="pb-2 text-xl">
                  {publisher}
                </h3>
                <ul className="border-b border-rule">
                  {items.map((s) => (
                    <li key={s.key} className="grid gap-x-6 gap-y-2 border-t border-rule py-3.5 md:grid-cols-[minmax(0,1fr)_auto] xl:grid-cols-[minmax(0,2fr)_minmax(17rem,auto)_auto]">
                      <div className="min-w-0">
                        <p className="text-[17px] leading-snug font-black tracking-[-0.01em]">{s.title}</p>
                        <p className="mt-0.5 text-caption text-text-muted">
                          {s.geography}, {s.period}. Dataset {s.dataset_id}.
                        </p>
                      </div>
                      <dl className="grid grid-cols-3 gap-4 text-caption whitespace-nowrap">
                        <div>
                          <dt className="font-black">Rows</dt>
                          <dd className="tabular text-text">{fmtNum(s.rows_loaded)}</dd>
                        </div>
                        <div>
                          <dt className="font-black" title="Date the publisher last updated the dataset">
                            Updated
                          </dt>
                          <dd className="tabular text-text">{fmtDate(s.source_updated_at)}</dd>
                        </div>
                        <div>
                          <dt className="font-black" title="Date you last downloaded it">
                            Downloaded
                          </dt>
                          <dd className="tabular text-text">{fmtDate(s.retrieved_at)}</dd>
                        </div>
                      </dl>
                      <div className="flex flex-wrap items-center gap-2 md:col-span-2 xl:col-span-1 xl:justify-end">
                        {s.status === "loaded" && newer.has(s.key) ? <StatusBadge tone="caution">Newer version out</StatusBadge> : <StatusBadge tone={STATUS_TONE[s.status]}>{STATUS_TEXT[s.status]}</StatusBadge>}
                        <Button size="sm" variant="ghost" onClick={() => setDictionaryFor(s)}>
                          <BookOpen aria-hidden /> Columns<span className="sr-only"> for {s.title}</span>
                        </Button>
                        <a href={s.landing_page} target="_blank" rel="noopener noreferrer" className="inline-flex h-8 items-center gap-1.5 px-2.5 text-[13px] font-bold underline underline-offset-4 hover:bg-pink-soft">
                          Website <ExternalLink className="size-3.5" aria-hidden />
                          <span className="sr-only">for {s.title} (opens in a new tab)</span>
                        </a>
                      </div>
                      <details className="text-caption text-text-muted md:col-span-2 xl:col-span-3">
                        <summary className="cursor-pointer hover:text-text">How it was made, terms of use and API address</summary>
                        <div className="mt-2 grid max-w-4xl gap-2">
                          <p>{s.methodology}</p>
                          <p>
                            <b className="text-text">Terms: </b>
                            {s.terms}
                          </p>
                          <p className="break-all">
                            <b className="text-text">API address: </b>
                            <code className="font-mono text-[11px]">{s.api_endpoint}</code>
                          </p>
                        </div>
                      </details>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </Section>

      <QualitySection quality={quality} />
      <RunsSection runs={runs} />
      <DictionarySheet source={dictionaryFor} onClose={() => setDictionaryFor(null)} />
    </>
  );
}

function QualitySection({ quality }: { quality: ReturnType<typeof useApi<QualityReport>> }) {
  const [onlyGaps, setOnlyGaps] = useState("gaps");
  if (quality.error) return <Section title="Checks"><ErrorState error={quality.error} onRetry={quality.reload} /></Section>;
  if (quality.loading || !quality.data) return <Section title="Checks"><LoadingBlock rows={5} /></Section>;
  const q = quality.data.data;
  const complete = q.places_coverage.filter((c) => c.status === "complete").length;
  const incomplete = q.places_coverage.filter((c) => c.status !== "complete");
  const missing = onlyGaps === "gaps" ? q.missingness.filter((m) => m.missing > 0) : q.missingness;

  return (
    <Section title="Checks" description="These run each time you open the page. Problems are reported here and left as published.">
      <MetricRow>
        <Metric label="Estimates outside their own range" value={fmtNum(q.ci_violations)} detail="Should be 0" />
        <Metric label="States with every county measure" value={`${complete} of ${q.places_coverage.length}`} detail={incomplete.length ? `Gaps in ${incomplete.map((c) => `${c.state_abbr} (${c.measures_present} of ${c.measures_total})`).join(", ")}` : "Counting D.C."} />
        <Metric label="Counties with no Medicare data" value={fmtNum(q.unmatched_counties.length)} detail="CDC has them, CMS doesn’t" />
        <Metric label="Links between datasets" value={fmtNum(q.linkage.length)} detail="Matched by county code or hospital number" />
      </MetricRow>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Figure title="How well the datasets match up" note={q.linkage.map((l) => l.note).join(" ")}>
          <BarList label="Match rates" labelWidth="26rem" rows={q.linkage.map((l) => ({ id: l.name, label: l.name, value: l.match_rate * 100, annotation: `${fmtNum(l.matched)}/${fmtNum(l.left_keys)}` }))} format={(v) => fmtPct(v)} max={100} />
        </Figure>
        <Figure title="Counties with no Medicare data">
          {q.unmatched_counties.length ? (
            <DataTable
              caption="Counties with no Medicare data"
              compact
              pageSize={8}
              rows={q.unmatched_counties}
              rowKey={(c) => c.county_fips}
              columns={[
                { key: "county_name", header: "County" },
                { key: "state_abbr", header: "State" },
                { key: "county_fips", header: "County code (FIPS)" },
                { key: "year", header: "Year", numeric: true },
              ]}
            />
          ) : (
            <EmptyState title="Every county matches" />
          )}
        </Figure>
      </div>

      <Figure
        className="mt-6"
        title="Empty values, column by column"
        actions={<Segmented label="Columns" hideLabel value={onlyGaps} onChange={setOnlyGaps} options={[{ value: "gaps", label: "Only with gaps" }, { value: "all", label: "All" }]} />}
      >
        <BarList
          label="Percent missing by table column"
          labelWidth="18rem"
          rows={[...missing].sort((a, b) => b.missing_pct - a.missing_pct).map((m) => ({ id: `${m.table}.${m.column}`, label: `${m.table}.${m.column}`, value: m.missing_pct, color: m.missing_pct > 50 ? chart.reference : chart.focus, annotation: `${fmtNum(m.missing)}/${fmtNum(m.rows)}` }))}
          format={(v) => fmtPct(v, 2)}
          max={100}
        />
        <p className="mt-3 text-caption text-text-muted">Footnote and flag columns are usually empty, so look at the value columns.</p>
      </Figure>
    </Section>
  );
}

function RunsSection({ runs }: { runs: ReturnType<typeof useApi<RunRecord[]>> }) {
  const rows = runs.data?.data ?? [];
  return (
    <Section
      title="Download history"
      description="Newest first. The original files stay on your disk."
      actions={
        <ExportButtons
          request={() => ({
            filename: "ingestion_runs",
            columns: ["run_id", "dataset_key", "started_at", "finished_at", "status", "records_fetched", "records_loaded", "duplicates_dropped", "invalid_dropped", "error_message", "raw_path"].map((k) => ({ key: k, label: k })),
            rows: rows as unknown as Record<string, unknown>[],
            dataset_keys: [],
          })}
        />
      }
    >
      {runs.error ? (
        <ErrorState error={runs.error} onRetry={runs.reload} />
      ) : runs.loading ? (
        <LoadingBlock rows={6} />
      ) : (
        <DataTable<RunRecord>
          caption="Downloads"
          rows={rows}
          rowKey={(r) => String(r.run_id)}
          pageSize={12}
          initialSort={{ key: "run_id", dir: "desc" }}
          columns={[
            { key: "run_id", header: "No.", numeric: true },
            { key: "title", header: "Dataset", className: "max-w-80" },
            { key: "started_at", header: "Started", render: (r) => `${fmtDate(r.started_at.slice(0, 10))} ${r.started_at.slice(11, 16)} UTC` },
            { key: "finished_at", header: "Seconds", numeric: true, value: seconds, render: (r) => fmtNum(seconds(r), 1) },
            { key: "status", header: "Status", render: (r) => <StatusBadge tone={r.status === "success" ? "good" : r.status === "failed" ? "critical" : "caution"}>{r.status === "success" ? "Done" : r.status === "failed" ? "Failed" : r.status}</StatusBadge> },
            { key: "records_loaded", header: "Rows kept", numeric: true, render: (r) => fmtNum(r.records_loaded) },
            { key: "duplicates_dropped", header: "Repeats dropped", numeric: true, render: (r) => fmtNum(r.duplicates_dropped) },
            { key: "invalid_dropped", header: "Bad rows dropped", numeric: true, render: (r) => fmtNum(r.invalid_dropped) },
            { key: "error_message", header: "Error", className: "max-w-72 text-critical", render: (r) => r.error_message ?? "" },
          ]}
        />
      )}
    </Section>
  );
}

function DictionarySheet({ source, onClose }: { source: SourceRecord | null; onClose: () => void }) {
  const dict = useApi<{ field: string; label: string; dtype: string; description: string }[]>(source ? `dictionary:${source.key}` : null, (s) => apiGet(`/api/dictionary/${encodeURIComponent(source?.key ?? "")}`, undefined, s));
  return (
    <Sheet open={!!source} onOpenChange={(o) => !o && onClose()} title={source ? `Columns in ${source.title}` : ""} description={source ? `${source.source} dataset ${source.dataset_id}` : undefined} width="max-w-3xl">
      {source?.dictionary_url ? (
        <a href={source.dictionary_url} target="_blank" rel="noopener noreferrer" className="mb-4 inline-flex items-center gap-1.5 text-sm font-bold underline underline-offset-4 hover:text-accent">
          The publisher’s own guide <ExternalLink className="size-3.5" aria-hidden />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      ) : null}
      {dict.error ? (
        <ErrorState error={dict.error} onRetry={dict.reload} />
      ) : dict.loading || !dict.data ? (
        <LoadingBlock rows={8} />
      ) : dict.data.data.length ? (
        <DataTable
          caption="Fields"
          compact
          pageSize={80}
          rows={dict.data.data}
          rowKey={(r) => r.field}
          columns={[
            { key: "field", header: "Field", render: (r) => <code className="font-mono text-[11.5px]">{r.field}</code> },
            { key: "label", header: "Label" },
            { key: "dtype", header: "Type" },
            { key: "description", header: "Description", className: "max-w-96 text-text-muted" },
          ]}
        />
      ) : (
        <EmptyState title="The publisher doesn’t list its columns">
          Use the publisher’s guide above.
        </EmptyState>
      )}
    </Sheet>
  );
}
