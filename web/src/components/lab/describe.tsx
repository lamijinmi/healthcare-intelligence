"use client";

import { BarList } from "@/components/charts/simple";
import { EmptyState, ErrorState, ExportButtons, Figure, LoadingBlock } from "@/components/data/panel";
import { DataTable } from "@/components/data/table";
import { chart } from "@/lib/chart";
import { apiPost } from "@/lib/api";
import { fmtNum, fmtPct, fmtStat } from "@/lib/format";
import type { DescribeRow, LabExplore, LabRequest } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function useExplore(request: LabRequest, variables: string[]) {
  const key = variables.length ? `lab-explore:${request.kind}:${request.value_type}:${request.state}:${variables.join(",")}` : null;
  return useApi<LabExplore>(key, (s) => apiPost("/api/lab/explore", { ...request, variables }, s));
}

export const DATASET_KEYS: Record<LabRequest["kind"], string[]> = {
  places: ["cdc_places_county"],
  places_medicare: ["cdc_places_county", "cms_geo_variation"],
  hospitals: ["cms_hospital_general", "cms_inpatient_provider"],
};

export const unitName = (request: LabRequest) => (request.kind === "hospitals" ? "hospitals" : "counties");

export function DescribeView({ request, variables, idCols }: { request: LabRequest; variables: string[]; idCols: string[] }) {
  const explore = useExplore(request, variables);
  if (!variables.length) return <EmptyState title="Pick at least one measure" />;
  if (explore.error) return <ErrorState error={explore.error} onRetry={explore.reload} />;
  if (explore.loading || !explore.data) return <LoadingBlock rows={6} />;
  const d = explore.data.data;
  const label = (v: string) => d.labels[v] ?? v;

  return (
    <Figure
      title="Summary of each measure"
      subtitle={`${fmtNum(d.rows.length)} ${unitName(request)}. Missing values are left out.`}
      sources={explore.data.meta.sources}
      dimmed={explore.refreshing}
      actions={
        <ExportButtons
          label="Analysis data"
          request={() => ({
            filename: `lab_${request.kind}_${request.state || "US"}`,
            columns: [...idCols, ...variables].map((k) => ({ key: k, label: d.labels[k] ?? k })),
            rows: d.rows,
            dataset_keys: DATASET_KEYS[request.kind],
            notes: (explore.data?.meta.notes as string[] | undefined) ?? [],
          })}
        />
      }
    >
      <DataTable<DescribeRow>
        caption="Summary statistics by variable"
        rows={d.describe}
        rowKey={(r) => r.variable}
        pageSize={60}
        columns={[
          { key: "variable", header: "Measure", render: (r) => label(r.variable) },
          { key: "n", header: "Count", numeric: true, render: (r) => fmtNum(r.n) },
          { key: "missing_pct", header: "Missing", numeric: true, render: (r) => fmtPct(r.missing_pct) },
          { key: "mean", header: "Average", numeric: true, render: (r) => fmtStat(r.mean) },
          { key: "sd", header: "Spread (SD)", numeric: true, render: (r) => fmtStat(r.sd) },
          { key: "median", header: "Middle", numeric: true, render: (r) => fmtStat(r.median) },
          { key: "iqr", header: "Middle half", numeric: true, render: (r) => (r.q1 == null || r.q3 == null ? "—" : `${fmtStat(r.q1)} to ${fmtStat(r.q3)}`) },
        ]}
      />
    </Figure>
  );
}

export function MissingView({ request, variables, grouped }: { request: LabRequest; variables: string[]; grouped: boolean }) {
  const explore = useExplore(request, variables);
  if (!variables.length) return <EmptyState title="Pick at least one measure" />;
  if (explore.error) return <ErrorState error={explore.error} onRetry={explore.reload} />;
  if (explore.loading || !explore.data) return <LoadingBlock rows={6} />;
  const d = explore.data.data;
  const label = (v: string) => d.labels[v] ?? v;
  const complete = Math.min(...d.missing.map((m) => m.complete_rows_if_used));
  const groupCol = grouped ? Object.keys(d.missing_by_group?.[0] ?? {}).find((k) => !variables.includes(k)) : undefined;
  const gaps = (d.missing_by_group ?? []).filter((g) => variables.some((v) => Number(g[v] ?? 0) > 0));

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Figure
        title="How much is missing"
        subtitle={`Share of ${fmtNum(d.rows.length)} ${unitName(request)} with no value`}
        sources={explore.data.meta.sources}
        note={`Using all of these together leaves at most ${fmtNum(complete)} ${unitName(request)}.`}
      >
        <BarList
          label="Percent missing by variable"
          rows={[...d.missing].sort((a, b) => b.missing_pct - a.missing_pct).map((m) => ({ id: m.variable, label: label(m.variable), value: m.missing_pct, color: m.missing_pct > 20 ? chart.reference : chart.focus }))}
          format={(v) => fmtPct(v)}
          max={100}
        />
      </Figure>
      {grouped && groupCol ? (
        <Figure title="Which states have gaps" subtitle={`Share of each state’s ${unitName(request)} with no value`}>
          {gaps.length ? (
            <DataTable
              caption="Percent missing by state"
              compact
              pageSize={15}
              rows={gaps}
              rowKey={(g) => String(g[groupCol])}
              columns={[{ key: groupCol, header: "State" }, ...variables.map((v) => ({ key: v, header: label(v), numeric: true, render: (g: Record<string, string | number | null>) => fmtPct(Number(g[v] ?? 0), 0) }))]}
            />
          ) : (
            <EmptyState title="No state has gaps in these measures" />
          )}
        </Figure>
      ) : null}
    </div>
  );
}
