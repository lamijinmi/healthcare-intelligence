"use client";

import { ExternalLink, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { Choropleth } from "@/components/charts/choropleth";
import { BarList } from "@/components/charts/simple";
import { YearColumns } from "@/components/charts/stats";
import { EmptyState, ErrorState, ExportButtons, Figure, LoadingBlock, Section } from "@/components/data/panel";
import { Metric, MetricRow, SourceLabel, TrialStatus } from "@/components/data/record";
import { Button } from "@/components/ui/button";
import { Chips, Methodology, TextField } from "@/components/ui/controls";
import { apiGet } from "@/lib/api";
import { fmtDate, fmtNum, fmtPct, plural } from "@/lib/format";
import { STATES } from "@/lib/geo";
import { countBy, describeSearch, parseSearchParams, splitList, studiesByState, studyUrl, topConditions } from "@/lib/trials";
import type { GeoJson, Study, TrialResults } from "@/lib/types";
import { useApi } from "@/lib/use-api";

import { StudySheet } from "./study-sheet";

const PAGE = 18;
const RECRUITING = "RECRUITING";

function StudyRow({ study, onOpen }: { study: Study; onOpen: () => void }) {
  const url = studyUrl(study.nct_id);
  const people = study.enrollment != null ? `${fmtNum(study.enrollment)} people${study.enrollment_type === "ESTIMATED" ? " planned" : ""}` : "";
  const start = study.start_date ? `${study.start_date > new Date().toISOString() ? "starts" : "started"} ${fmtDate(study.start_date.slice(0, 7))}` : "";
  const phase = /^Not /.test(study.phase_label) ? "" : study.phase_label;
  return (
    <li className="grid gap-x-8 gap-y-2 border-t border-rule py-3.5 md:grid-cols-[minmax(0,1fr)_auto]">
      <div className="min-w-0">
        <h3 className="text-[17px] leading-snug tracking-[-0.01em]">
          <button type="button" onClick={onOpen} className="text-left underline decoration-1 underline-offset-4 hover:text-accent">
            {study.brief_title}
          </button>
        </h3>
        <p className="mt-1 text-sm">{[study.lead_sponsor ?? "Sponsor not listed", phase, people, start].filter(Boolean).join(", ")}</p>
        <p className="mt-0.5 line-clamp-1 text-caption text-text-muted">{splitList(study.conditions).join(", ")}</p>
      </div>
      <div className="flex items-start gap-4 md:flex-col md:items-end md:gap-1.5">
        <TrialStatus status={study.overall_status} label={study.status_label} />
        {url ? (
          <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-caption underline underline-offset-2 hover:text-accent">
            {study.nct_id} <ExternalLink className="size-3" aria-hidden />
            <span className="sr-only">on ClinicalTrials.gov (opens in a new tab)</span>
          </a>
        ) : null}
      </div>
    </li>
  );
}

export function TrialResultsView({ searchKey, focusState }: { searchKey: string; focusState: string | null }) {
  const res = useApi<TrialResults>(`trials:${searchKey}`, (s) => apiGet(`/api/trials/searches/${encodeURIComponent(searchKey)}`, undefined, s));
  const statesGeo = useApi<GeoJson>("geo:states", (s) => apiGet("/api/geo/national/states", undefined, s));
  const [statusFilter, setStatusFilter] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [selected, setSelected] = useState<Study | null>(null);

  const data = res.data?.data;
  const studies = useMemo(() => data?.studies ?? [], [data]);
  const locations = useMemo(() => data?.locations ?? [], [data]);
  const stateCounts = useMemo(() => studiesByState(locations), [locations]);
  const statuses = useMemo(() => countBy(studies, (s) => s.overall_status), [studies]);
  const statusLabel = (code: string) => studies.find((s) => s.overall_status === code)?.status_label ?? code;

  if (res.error) return <ErrorState error={res.error} onRetry={res.reload} />;
  if (res.loading || !data) return <LoadingBlock rows={8} className="mt-8" />;

  const search = data.search;
  const q = query.trim().toLowerCase();
  const filtered = studies.filter(
    (s) =>
      (!statusFilter.length || statusFilter.includes(s.overall_status)) &&
      (!q || `${s.nct_id} ${s.brief_title} ${s.conditions ?? ""} ${s.interventions ?? ""} ${s.lead_sponsor ?? ""}`.toLowerCase().includes(q)),
  );
  const recruiting = studies.filter((s) => s.overall_status === RECRUITING).length;
  const industry = studies.filter((s) => s.sponsor_class === "INDUSTRY").length;
  const interventional = studies.filter((s) => s.study_type === "INTERVENTIONAL").length;
  const capped = search.total_count != null && search.total_count > search.fetched_count;
  const stateValues = new Map(STATES.map((s) => [s.fips, stateCounts.get(s.abbr) ?? 0]));
  const focusFips = focusState ? STATES.find((s) => s.abbr === focusState)?.fips : null;
  const thisYear = new Date().getFullYear();
  const label = describeSearch(search.params);
  const filterState = parseSearchParams(search.params).state;

  return (
    <div className={res.refreshing ? "opacity-60 transition-opacity" : undefined}>
      <MetricRow className="mt-8">
        <Metric
          label="Studies found"
          value={fmtNum(search.fetched_count)}
          detail={capped ? `The first ${fmtNum(search.fetched_count)} of ${fmtNum(search.total_count)}. Raise “Most to fetch” for more.` : "Every match on ClinicalTrials.gov"}
          emphasis
        />
        <Metric label="Recruiting" value={fmtNum(recruiting)} detail={`${fmtPct((recruiting / Math.max(1, studies.length)) * 100, 0)} of them, according to their sponsors`} />
        <Metric label="Testing a treatment" value={fmtNum(interventional)} detail="The rest observe patients or offer early access to a drug" />
        <Metric label="Run by a company" value={fmtPct((industry / Math.max(1, studies.length)) * 100, 0)} detail={plural(industry, "study", "studies")} />
      </MetricRow>
      <SourceLabel sources={res.data?.meta.sources} note={`${label.title}. ${label.scope}.`} />

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Figure title="Status">
          <BarList label="Studies by status" rows={statuses.map(([code, n]) => ({ id: code, label: statusLabel(code), value: n }))} />
        </Figure>
        <Figure title="Phase" subtitle="Only drug and biologic studies have phases.">
          <BarList label="Studies by phase" rows={countBy(studies, (s) => s.phase_label).map(([label, n]) => ({ id: label, label, value: n }))} />
        </Figure>
        <Figure title="Year started" note={`Bars from ${thisYear} on can include planned start dates.`}>
          <YearColumns years={studies.map((s) => s.start_year ?? Number.NaN)} label="Studies by start year" valueLabel="Studies" />
        </Figure>
        <Figure title="Conditions studied" subtitle="One study can list several.">
          <BarList label="Most-listed conditions" rows={topConditions(data.conditions, 10).map((c) => ({ id: c.label, label: c.label, value: c.studies }))} />
        </Figure>
      </div>

      <div className="mt-6">
        <Figure
          title="Where the studies run"
          subtitle="Studies with at least one site in each state"
          note={`${filterState ? `You searched for ${filterState}, so every study has a site there. ` : ""}A study counts once in each state where it has a site, and some sites may have stopped enrolling.`}
        >
          {statesGeo.data ? (
            <Choropleth geojson={statesGeo.data.data} values={stateValues} format={(v) => fmtNum(v)} legendTitle="Studies with a site" label="Matching studies with a site, by state" height={440} highlight={focusFips} />
          ) : statesGeo.error ? (
            <ErrorState error={statesGeo.error} onRetry={statesGeo.reload} />
          ) : (
            <LoadingBlock rows={5} />
          )}
        </Figure>
      </div>

      <Section
        title="Studies"
        description={`${plural(filtered.length, "study", "studies")}${filtered.length !== studies.length ? ` of ${fmtNum(studies.length)}` : ""}, best match first.`}
        actions={
          <ExportButtons
            request={() => ({
              filename: "clinical_trials",
              columns: [
                { key: "nct_id", label: "NCT ID" },
                { key: "brief_title", label: "Title" },
                { key: "status_label", label: "Overall status" },
                { key: "phase_label", label: "Phase" },
                { key: "study_type", label: "Study type" },
                { key: "conditions", label: "Conditions" },
                { key: "interventions", label: "Interventions" },
                { key: "lead_sponsor", label: "Lead sponsor" },
                { key: "sponsor_class", label: "Sponsor class" },
                { key: "enrollment", label: "Enrollment" },
                { key: "enrollment_type", label: "Enrollment type" },
                { key: "start_date", label: "Start date" },
                { key: "primary_completion_date", label: "Primary completion" },
                { key: "last_updated", label: "Last updated" },
                { key: "n_us_locations", label: "U.S. sites" },
                { key: "url", label: "Registry URL" },
              ],
              rows: filtered as unknown as Record<string, unknown>[],
              dataset_keys: ["ctgov_studies"],
              notes: [`Search: ${label.title} · ${label.scope}`, "Registry records are sponsor-reported; statuses and dates can lag."],
            })}
          />
        }
      >
        <div className="mb-5 flex flex-col gap-4 lg:flex-row lg:items-end">
          <TextField label="Find in these studies" value={query} onChange={(v) => { setQuery(v); setShown(PAGE); }} placeholder="Title, sponsor, treatment" icon={<Search className="size-4 text-text-muted" aria-hidden />} className="lg:w-80" />
          <Chips label="Status" value={statusFilter} onChange={(v) => { setStatusFilter(v); setShown(PAGE); }} options={statuses.map(([code, n]) => ({ value: code, label: `${statusLabel(code)} ${n}` }))} />
        </div>
        {filtered.length ? (
          <>
            <ul className="border-b border-rule">
              {filtered.slice(0, shown).map((s) => (
                <StudyRow key={s.nct_id} study={s} onOpen={() => setSelected(s)} />
              ))}
            </ul>
            {shown < filtered.length ? (
              <div className="mt-5 flex justify-center">
                <Button onClick={() => setShown((n) => n + PAGE * 2)}>Show {fmtNum(Math.min(PAGE * 2, filtered.length - shown))} more of {fmtNum(filtered.length - shown)}</Button>
              </div>
            ) : null}
          </>
        ) : (
          <EmptyState title="No study matches" action={<Button size="sm" onClick={() => { setQuery(""); setStatusFilter([]); }}>Clear filters</Button>}>
            Clear the filters to see all {fmtNum(studies.length)} studies.
          </EmptyState>
        )}
      </Section>

      <div className="mt-12">
        <Methodology title="About ClinicalTrials.gov">
          <p>
            The National Library of Medicine runs ClinicalTrials.gov, and the people running each study write its entry. An entry tells you what a study plans to do. It does not tell
            you whether a treatment works or is safe, and its status can be out of date.
          </p>
        </Methodology>
      </div>
      <StudySheet study={selected} locations={locations} focusState={focusState} onClose={() => setSelected(null)} />
    </div>
  );
}
