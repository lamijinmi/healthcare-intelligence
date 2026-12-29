"use client";

import { AlertTriangle, LoaderCircle, Play } from "lucide-react";
import { useState } from "react";

import { BarList } from "@/components/charts/simple";
import { ScatterPlot } from "@/components/charts/stats";
import { EmptyState, ErrorState, Figure } from "@/components/data/panel";
import { DataTable } from "@/components/data/table";
import { Button } from "@/components/ui/button";
import { Chips, Segmented, Select } from "@/components/ui/controls";
import { apiPost, ApiRequestError, type Envelope } from "@/lib/api";
import { fmtNum, fmtStat } from "@/lib/format";
import type { LabModel, LabRequest } from "@/lib/types";

import { unitName } from "./describe";

const SPLIT_LABEL: Record<string, string> = {
  train: "Data it learned from",
  test: "Data it hadn’t seen",
  "test baseline (train mean)": "Just guessing the average",
};

/** R² as a share of the variation. Below zero means worse than knowing the hidden places’ own average, so nothing is explained. */
const explained = (r2: number | null) => ((r2 ?? 0) > 0 ? `${fmtNum((r2 ?? 0) * 100)}%` : "none");

export function ModelView({ request, variables, labels, grouped }: { request: LabRequest; variables: string[]; labels: Record<string, string>; grouped: boolean }) {
  const [target, setTarget] = useState(variables[0] ?? "");
  const [excluded, setExcluded] = useState<string[]>([]);
  const [modelType, setModelType] = useState<"ridge" | "random_forest">("ridge");
  const [holdoutGroups, setHoldoutGroups] = useState(true);
  const [testSize, setTestSize] = useState("0.25");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiRequestError | null>(null);
  const [result, setResult] = useState<Envelope<LabModel> | null>(null);

  const label = (v: string) => labels[v] ?? v;
  const candidates = variables.filter((v) => v !== target);
  const features = candidates.filter((v) => !excluded.includes(v));

  if (variables.length < 2) return <EmptyState title="Pick at least two measures: one to predict and one to predict it from" />;

  const fit = async () => {
    setPending(true);
    setError(null);
    try {
      setResult(
        await apiPost<LabModel>("/api/lab/model", {
          ...request,
          target,
          features,
          model_type: modelType,
          holdout_groups: grouped && holdoutGroups,
          test_size: Number(testSize),
          seed: 42,
        }),
      );
    } catch (e) {
      setError(e instanceof ApiRequestError ? e : new ApiRequestError(String(e), 0, "unknown"));
    } finally {
      setPending(false);
    }
  };

  const m = result?.data;
  const test = m?.metrics.find((x) => x.split === "test");

  return (
    <>
      <div>
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_auto_auto]">
          <Select label="Predict" value={target} onChange={(v) => { setTarget(v); setExcluded([]); }} options={variables.map((v) => ({ value: v, label: label(v) }))} />
          <Segmented
            label="Model"
            value={modelType}
            onChange={(v) => setModelType(v as typeof modelType)}
            options={[
              { value: "ridge", label: "Ridge regression", hint: "Straight-line relationships. A good first try." },
              { value: "random_forest", label: "Random forest", hint: "Finds curves and combinations, but can memorize small samples" },
            ]}
          />
          <Select label="Held back" value={testSize} onChange={setTestSize} options={["0.2", "0.25", "0.3"].map((v) => ({ value: v, label: `${Number(v) * 100}%` }))} className="w-28" />
        </div>
        <div className="mt-4">
          <Chips
            label={`Predict it from (${features.length} of ${candidates.length})`}
            value={features}
            onChange={(next) => setExcluded(candidates.filter((v) => !next.includes(v)))}
            options={candidates.map((v) => ({ value: v, label: label(v) }))}
          />
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3">
          <Button variant="primary" onClick={fit} disabled={pending || !features.length}>
            {pending ? <LoaderCircle className="animate-spin" aria-hidden /> : <Play aria-hidden />}
            {pending ? "Working…" : "Run it"}
          </Button>
          {grouped ? (
            <label className="flex items-center gap-2 text-caption text-text-muted">
              <input type="checkbox" checked={holdoutGroups} onChange={(e) => setHoldoutGroups(e.target.checked)} className="size-4 accent-accent" />
              Hold back whole states (a harder, fairer test)
            </label>
          ) : (
            <p className="text-caption text-text-muted">Neighbors tend to look alike, so scores within one state run a little high.</p>
          )}
          {!features.length ? <p className="text-caption text-critical">Pick at least one measure to predict from.</p> : null}
        </div>
      </div>

      {error ? <div className="mt-6"><ErrorState error={error} onRetry={fit} /></div> : null}

      {m ? (
        <div className={pending ? "opacity-55 transition-opacity" : undefined}>
          <p role="note" className="mt-8 flex items-start gap-2 bg-caution-soft px-4 py-3 text-sm">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-caution" aria-hidden />
            <span>
              {m.shared_inputs ? <b className="mb-1 block">{m.shared_inputs}</b> : null}
              {String(result?.meta.disclaimer ?? "Exploratory and associational; not a validated model.")} A good score doesn&rsquo;t mean one measure causes another.
            </span>
          </p>
          <div className="mt-6 grid gap-6">
            <Figure
              exploratory
              title={`How well it predicts ${label(m.target)}`}
              subtitle={`${m.model_type === "ridge" ? "Ridge regression" : "Random forest"}, learning from about ${fmtNum(m.n_train)} ${unitName(request)} and tested on about ${fmtNum(m.n_test)}. Split: ${m.split}.`}
              sources={result?.meta.sources}
              note={`Typical means the middle result of ${fmtNum(m.n_splits)} splits. Guessing the average scores below 0 because it uses the average of the ${unitName(request)} it learned from, not the hidden ones.`}
            >
              {test?.r2 != null ? (
                <p className="mb-4">
                  On data it hadn’t seen, the model typically explains {explained(test.r2)} of the variation. Across {fmtNum(m.n_splits)} random splits, each hiding different {unitName(request)}, it mostly ranged from {explained(test.r2_low)} to {explained(test.r2_high)}.
                  {m.lost_to_guessing === 0 ? ` It beat guessing the average in all ${fmtNum(m.n_splits)}.` : null}
                </p>
              ) : null}
              <DataTable
                caption="Model performance"
                compact
                rows={m.metrics}
                rowKey={(r) => r.split}
                columns={[
                  { key: "split", header: "Tested on", render: (r) => SPLIT_LABEL[r.split] ?? r.split },
                  { key: "r2", header: "Typical R²", numeric: true, render: (r) => fmtStat(r.r2) },
                  { key: "r2_low", header: "Middle 95% of splits", numeric: true, render: (r) => `${fmtStat(r.r2_low)} to ${fmtStat(r.r2_high)}` },
                  { key: "mae", header: "Typical miss (MAE)", numeric: true, render: (r) => fmtStat(r.mae) },
                  { key: "rmse", header: "Typical RMSE", numeric: true, render: (r) => fmtStat(r.rmse) },
                ]}
              />
              {m.warnings.length ? (
                <ul className="mt-4 flex flex-col gap-1.5 text-caption text-caution">
                  {m.warnings.map((w) => (
                    <li key={w} className="flex gap-1.5">
                      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                      {w}
                    </li>
                  ))}
                </ul>
              ) : null}
            </Figure>
            <Figure exploratory title="What the prediction leans on" subtitle="How far R² drops when one measure is scrambled, in one split with a typical score">
              <BarList
                label="Importance of each measure"
                rows={[...m.importance].sort((a, b) => b.importance_mean - a.importance_mean).map((i) => ({ id: i.feature, label: label(i.feature), value: Math.max(0, i.importance_mean), annotation: `± ${fmtStat(i.importance_sd)}` }))}
                format={fmtStat}
              />
            </Figure>
          </div>
          <Figure exploratory className="mt-6" title="Predicted and actual" subtitle="Dots on the line were predicted exactly. From the same typical split.">
            <ScatterPlot points={m.predictions.map((p, i) => ({ x: p.actual, y: p.predicted, label: `Held-back point ${i + 1}` }))} xLabel={`Actual ${label(m.target)}`} yLabel="Predicted" diagonal xFormat={fmtStat} yFormat={fmtStat} />
          </Figure>
        </div>
      ) : !error ? (
        <div className="mt-6">
          <EmptyState title="Nothing run yet">Choose what to predict, then press Run it. You’ll also see how well guessing the average does.</EmptyState>
        </div>
      ) : null}
    </>
  );
}
