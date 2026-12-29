"use client";

import { useState } from "react";

import { ErrorState, LoadingBlock, PageHeader } from "@/components/data/panel";
import { SourceLabel } from "@/components/data/record";
import { CorrelationsView } from "@/components/lab/correlations";
import { DescribeView, MissingView } from "@/components/lab/describe";
import { ModelView } from "@/components/lab/model";
import { Button } from "@/components/ui/button";
import { Chips, Methodology, Segmented, Select, TabList, TabPanel, Tabs } from "@/components/ui/controls";
import { apiGet, apiPost } from "@/lib/api";
import { fmtNum } from "@/lib/format";
import { useGeo } from "@/lib/geo-context";
import type { LabFrameInfo, LabKind, LabRequest } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { useQueryParam } from "@/lib/use-query-param";

const KINDS: LabKind[] = ["places", "places_medicare", "hospitals"];
const VIEWS = ["describe", "missing", "correlations", "model"] as const;

export default function LabPage() {
  const { geo, geoLabel, isNational } = useGeo();
  const [kind, setKind] = useQueryParam("dataset", "places", KINDS);
  const [valueType, setValueType] = useQueryParam("estimate", "AgeAdjPrv", ["AgeAdjPrv", "CrdPrv"]);
  const frames = useApi<Record<string, string>>("lab-frames", (s) => apiGet("/api/lab/frames", undefined, s));
  const request: LabRequest = { kind: kind as LabKind, value_type: valueType as LabRequest["value_type"], state: isNational ? "" : geo };
  const frameKey = `lab-frame:${request.kind}:${request.value_type}:${request.state}`;
  const frame = useApi<LabFrameInfo>(frameKey, (s) => apiPost("/api/lab/frame", request, s));

  return (
    <>
      <PageHeader
        title="Data science lab"
        lede="Pick some measures, then see how they move together or try predicting one from the others."
      />

      <div className="mt-8 flex flex-wrap items-end gap-4">
        <Select
          label="Data"
          value={kind}
          onChange={setKind}
          options={KINDS.map((k) => ({ value: k, label: frames.data?.data[k] ?? k }))}
          className="w-full max-w-xl"
        />
        {kind !== "hospitals" ? (
          <Segmented
            label="County rates"
            value={valueType}
            onChange={setValueType}
            options={[
              { value: "AgeAdjPrv", label: "Age-adjusted", hint: "Use this to compare places" },
              { value: "CrdPrv", label: "Actual share", hint: "The estimated share of adults affected" },
            ]}
          />
        ) : null}
        <p className="text-caption text-text-muted">
          Using {kind === "hospitals" ? "hospitals" : "counties"} in <b className="text-text">{isNational ? "the United States" : geoLabel}</b>. Change the state in the top bar.
        </p>
      </div>

      {frame.error ? (
        <div className="mt-6">
          <ErrorState error={frame.error} onRetry={frame.reload} />
        </div>
      ) : frame.loading || !frame.data ? (
        <LoadingBlock rows={6} className="mt-6" />
      ) : (
        <LabWorkspace key={frameKey} request={request} info={frame.data.data} sources={frame.data.meta.sources} />
      )}
    </>
  );
}

function LabWorkspace({ request, info, sources }: { request: LabRequest; info: LabFrameInfo; sources: Parameters<typeof SourceLabel>[0]["sources"] }) {
  const [view, setView] = useQueryParam("view", "describe", VIEWS);
  const [selected, setSelected] = useState<string[]>(info.defaults);
  const labels = Object.fromEntries(info.variables.map((v) => [v.key, v.label]));
  // Keep the catalogue order so tables and the matrix read consistently.
  const variables = info.variables.map((v) => v.key).filter((k) => selected.includes(k));

  return (
    <>
      <section className="mt-8 border-t-[6px] border-ink pt-3" aria-labelledby="lab-vars">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <h2 id="lab-vars" className="text-[1.625rem] leading-tight">
            Measures <span className="tabular text-base font-normal tracking-normal">{fmtNum(variables.length)} of {fmtNum(info.variables.length)} picked</span>
          </h2>
          <div className="flex gap-2">
            <Button size="sm" variant="ghost" onClick={() => setSelected(info.defaults)}>
              Use the suggested ones
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setSelected([])} disabled={!selected.length}>
              Clear
            </Button>
          </div>
        </div>
        <div className="mt-3">
          <Chips label="Measures to include" value={selected} onChange={setSelected} options={info.variables.map((v) => ({ value: v.key, label: v.label }))} />
        </div>
        <SourceLabel
          sources={sources}
          note={`${fmtNum(info.units)} ${request.kind === "hospitals" ? "hospitals" : "counties"}.${info.link ? ` ${fmtNum(info.link.matched)} of ${fmtNum(info.link.places_counties)} also have Medicare data for ${info.link.year}.` : ""}`}
        />
      </section>

      <Tabs value={view} onValueChange={setView} className="mt-8">
        <TabList
          label="Lab views"
          tabs={[
            { value: "describe", label: "Summary" },
            { value: "missing", label: "Missing data" },
            { value: "correlations", label: "Correlations" },
            { value: "model", label: "Prediction" },
          ]}
        />
        <TabPanel value="describe">
          <DescribeView request={request} variables={variables} idCols={info.id_cols} />
        </TabPanel>
        <TabPanel value="missing">
          <MissingView request={request} variables={variables} grouped={info.grouped} />
        </TabPanel>
        <TabPanel value="correlations">
          <CorrelationsView request={request} variables={variables} />
        </TabPanel>
        <TabPanel value="model">
          <ModelView key={variables.join(",")} request={request} variables={variables} labels={labels} grouped={info.grouped} />
        </TabPanel>
      </Tabs>

      <div className="mt-12">
        <Methodology title="Before you draw conclusions">
          <ul className="list-disc space-y-1 pl-5">
            {info.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
            <li>Each data point is a county or a hospital. A pattern across counties may not hold for the people who live in them.</li>
            <li>Anything with a missing value is left out, so check the Missing data tab first.</li>
          </ul>
        </Methodology>
      </div>
    </>
  );
}
