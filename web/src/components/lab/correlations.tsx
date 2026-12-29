"use client";

import { useState } from "react";

import { CorrelationGrid } from "@/components/charts/simple";
import { ScatterPlot } from "@/components/charts/stats";
import { EmptyState, ErrorState, ExportButtons, Figure, LoadingBlock } from "@/components/data/panel";
import { DataTable } from "@/components/data/table";
import { Segmented } from "@/components/ui/controls";
import { apiPost } from "@/lib/api";
import { fmtNum, fmtP, fmtStat } from "@/lib/format";
import type { CorrelationPair, LabCorrelations, LabRequest } from "@/lib/types";
import { useApi } from "@/lib/use-api";

import { DATASET_KEYS, unitName, useExplore } from "./describe";

/** The grid stays legible up to this many variables; the API accepts more. */
export const MAX_CORRELATION_VARIABLES = 12;

function unitLabel(row: Record<string, string | number | null>): string {
  if (row.facility_name) return `${row.facility_name} (${row.state ?? ""})`;
  return `${row.county_name ?? row.county_fips}, ${row.state_abbr ?? ""}`;
}

export function CorrelationsView({ request, variables }: { request: LabRequest; variables: string[] }) {
  const [method, setMethod] = useState<"spearman" | "pearson">("spearman");
  const [correction, setCorrection] = useState<"holm" | "bh">("holm");
  const [picked, setPair] = useState<[string, string] | null>(null);
  // A pair stops counting once either measure is unpicked.
  const pair = picked && picked.every((v) => variables.includes(v)) ? picked : null;
  const tooMany = variables.length > MAX_CORRELATION_VARIABLES;
  const key = variables.length >= 2 && !tooMany ? `lab-corr:${request.kind}:${request.value_type}:${request.state}:${method}:${correction}:${variables.join(",")}` : null;
  const corr = useApi<LabCorrelations>(key, (s) => apiPost("/api/lab/correlations", { ...request, variables, method, correction }, s));
  const explore = useExplore(request, pair ? variables : []);

  if (variables.length < 2) return <EmptyState title="Pick at least two measures" />;
  if (tooMany) {
    return (
      <EmptyState title={`Pick ${MAX_CORRELATION_VARIABLES} measures or fewer`}>
        You have {fmtNum(variables.length)}. More pairs also means more matches by chance.
      </EmptyState>
    );
  }
  if (corr.error) return <ErrorState error={corr.error} onRetry={corr.reload} />;
  if (corr.loading || !corr.data) return <LoadingBlock rows={8} />;

  const c = corr.data.data;
  const label = (v: string) => c.labels[v] ?? v;
  const notes = (corr.data.meta.notes as string[] | undefined) ?? [];
  const pairs = [...c.pairs].sort((a, b) => Math.abs(b.r ?? 0) - Math.abs(a.r ?? 0));
  const scatterRows = pair && explore.data ? explore.data.data.rows.filter((r) => typeof r[pair[0]] === "number" && typeof r[pair[1]] === "number") : [];
  const pairStats = pair ? c.pairs.find((p) => (p.var_a === pair[0] && p.var_b === pair[1]) || (p.var_a === pair[1] && p.var_b === pair[0])) : undefined;

  return (
    <>
      <div className="mb-5 flex flex-wrap gap-4">
        <Segmented
          label="Method"
          value={method}
          onChange={(v) => setMethod(v as typeof method)}
          options={[
            { value: "spearman", label: "Spearman", hint: "Compares rankings, so a few extreme places matter less" },
            { value: "pearson", label: "Pearson", hint: "Looks for a straight-line pattern" },
          ]}
        />
        <Segmented
          label="Correction for many tests"
          value={correction}
          onChange={(v) => setCorrection(v as typeof correction)}
          options={[
            { value: "holm", label: "Holm", hint: "Strict: guards against even one false match" },
            { value: "bh", label: "Benjamini–Hochberg", hint: "Looser: accepts a small share of false matches" },
          ]}
        />
      </div>
      <div className="grid gap-6 2xl:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]">
        <Figure
          exploratory
          title="Which measures move together"
          subtitle="1 means they rise together, -1 means one falls as the other rises. Pick a cell to plot it."
          sources={corr.data.meta.sources}
          dimmed={corr.refreshing}
          note={
            <ul className="list-disc space-y-0.5 pl-4">
              {notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          }
        >
          <CorrelationGrid variables={c.variables} labels={c.labels} matrix={c.matrix} onSelect={(a, b) => setPair([a, b])} selected={pair} />
        </Figure>
        <Figure
          exploratory={!!pair}
          title={pair ? `${label(pair[1])} and ${label(pair[0])}` : "One pair up close"}
          subtitle={pairStats ? `r = ${fmtStat(pairStats.r)} (95% CI ${fmtStat(pairStats.ci_low)} to ${fmtStat(pairStats.ci_high)}), ${fmtNum(pairStats.n)} ${unitName(request)}` : undefined}
        >
          {!pair ? (
            <EmptyState title="Pick a cell in the grid">You’ll see every one of the {unitName(request)} behind that number.</EmptyState>
          ) : explore.error ? (
            <ErrorState error={explore.error} onRetry={explore.reload} />
          ) : !explore.data ? (
            <LoadingBlock rows={5} />
          ) : (
            <ScatterPlot points={scatterRows.map((r) => ({ x: r[pair[0]] as number, y: r[pair[1]] as number, label: unitLabel(r) }))} xLabel={label(pair[0])} yLabel={label(pair[1])} xFormat={fmtStat} yFormat={fmtStat} />
          )}
        </Figure>
      </div>

      <Figure
        exploratory
        className="mt-6"
        title="Every pair, strongest first"
        subtitle={`${fmtNum(c.n_tests)} tests, p-values adjusted with ${correction === "holm" ? "Holm" : "Benjamini–Hochberg"}`}
        note="With this many places, even a weak pattern can have a tiny p-value. Judge strength by r."
        actions={
          <ExportButtons
            request={() => ({
              filename: `correlations_${request.kind}_${request.state || "US"}`,
              columns: [
                { key: "var_a", label: "Variable A" },
                { key: "var_b", label: "Variable B" },
                { key: "n", label: "n" },
                { key: "r", label: `r (${method})` },
                { key: "ci_low", label: "95% CI low" },
                { key: "ci_high", label: "95% CI high" },
                { key: "p_value", label: "p" },
                { key: "p_adjusted", label: `p adjusted (${correction})` },
              ],
              rows: pairs.map((p) => ({ ...p, var_a: label(p.var_a), var_b: label(p.var_b) })),
              dataset_keys: DATASET_KEYS[request.kind],
              notes,
            })}
          />
        }
      >
        <DataTable<CorrelationPair>
          caption="Correlation pairs"
          compact
          pageSize={15}
          rows={pairs}
          rowKey={(p) => `${p.var_a}|${p.var_b}`}
          onRowSelect={(p) => setPair([p.var_a, p.var_b])}
          columns={[
            { key: "var_a", header: "Pair", render: (p) => `${label(p.var_a)} and ${label(p.var_b)}` },
            { key: "n", header: "Count", numeric: true, render: (p) => fmtNum(p.n) },
            { key: "r", header: "r", numeric: true, render: (p) => fmtStat(p.r) },
            { key: "ci_low", header: "95% CI", numeric: true, render: (p) => `${fmtStat(p.ci_low)} to ${fmtStat(p.ci_high)}` },
            { key: "p_adjusted", header: "Adjusted p", numeric: true, render: (p) => fmtP(p.p_adjusted) },
          ]}
        />
      </Figure>
    </>
  );
}
