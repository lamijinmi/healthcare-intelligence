"use client";

import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { chart } from "@/lib/chart";

export interface TrendPoint {
  year: number;
  focus?: number | null;
  focusBand?: [number, number] | null;
  reference?: number | null;
  referenceBand?: [number, number] | null;
}

interface TooltipPayload {
  payload?: TrendPoint;
}

function TrendTooltip({ active, payload, focusLabel, referenceLabel, format }: { active?: boolean; payload?: TooltipPayload[]; focusLabel: string; referenceLabel?: string; format: (v: number) => string }) {
  const p = payload?.[0]?.payload;
  if (!active || !p) return null;
  const row = (name: string, v?: number | null, band?: [number, number] | null, color?: string) =>
    v == null ? null : (
      <p className="flex items-baseline gap-2">
        <span className="inline-block size-2 rounded-full" style={{ background: color }} aria-hidden />
        <span className="text-on-ink-muted">{name}</span>
        <span className="tabular ml-auto font-semibold">{format(v)}</span>
        {band ? (
          <span className="tabular text-on-ink-muted">
            ({format(band[0])}–{format(band[1])})
          </span>
        ) : null}
      </p>
    );
  return (
    <div className="min-w-48 bg-ink px-3 py-2 text-caption text-on-ink">
      <p className="mb-1 font-semibold">{p.year}</p>
      {row(focusLabel, p.focus, p.focusBand, "#f59ab5")}
      {referenceLabel ? row(referenceLabel, p.reference, p.referenceBand, "#ffffff") : null}
      {p.focusBand || p.referenceBand ? <p className="mt-1 text-[10.5px] text-on-ink-muted">Parentheses: 95% confidence interval</p> : null}
    </div>
  );
}

/** Pads [min, max] and snaps it to a 1/2/5 x 10^n step so axis ticks land on round values. */
export function niceDomain(min: number, max: number, targetTicks = 5): { lo: number; hi: number; ticks: number[] } {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return { lo: 0, hi: 1, ticks: [0, 1] };
  const span = max - min || Math.abs(max) || 1;
  const raw = (span * 1.24) / (targetTicks - 1);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 5, 10].find((m) => m * mag >= raw) ?? 10) * mag;
  const lo = Math.floor((min - span * 0.12) / step) * step;
  const hi = Math.ceil((max + span * 0.12) / step) * step;
  const ticks: number[] = [];
  for (let t = lo; t <= hi + step / 2; t += step) ticks.push(Number(t.toPrecision(12)));
  return { lo, hi, ticks };
}

/** Year-over-year estimates with 95% CI bands; the national series is a graphite reference. */
export function TrendChart({
  data,
  focusLabel,
  referenceLabel,
  unit = "%",
  height = 300,
  format,
}: {
  data: TrendPoint[];
  focusLabel: string;
  referenceLabel?: string;
  unit?: string;
  height?: number;
  format?: (v: number) => string;
}) {
  const fmt = format ?? ((v: number) => `${v.toFixed(1)}${unit}`);
  const hasBands = data.some((d) => d.focusBand || d.referenceBand);
  const values = data.flatMap((d) => [d.focusBand?.[0], d.focusBand?.[1], d.referenceBand?.[0], d.referenceBand?.[1], d.focus, d.reference]).filter((v): v is number => typeof v === "number");
  const { lo, hi, ticks } = niceDomain(Math.min(...values), Math.max(...values));
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-4 text-caption text-text-muted" aria-hidden>
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 rounded" style={{ background: chart.focus }} />
          {focusLabel}
        </span>
        {referenceLabel ? (
          <span className="flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded" style={{ background: chart.reference }} />
            {referenceLabel}
          </span>
        ) : null}
        {hasBands ? (
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-4" style={{ background: chart.band }} />
            95% confidence interval
          </span>
        ) : null}
      </div>
      <div style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -8 }}>
            <CartesianGrid stroke={chart.grid} vertical={false} />
            <XAxis dataKey="year" tick={{ fill: chart.text, fontSize: 11 }} tickLine={false} axisLine={{ stroke: chart.axis }} allowDecimals={false} />
            <YAxis domain={[lo, hi]} ticks={ticks} tick={{ fill: chart.text, fontSize: 11 }} tickLine={false} axisLine={false} width={56} tickFormatter={(v: number) => fmt(v)} />
            <Tooltip content={<TrendTooltip focusLabel={focusLabel} referenceLabel={referenceLabel} format={fmt} />} cursor={{ stroke: chart.axis }} />
            {referenceLabel ? <Area dataKey="referenceBand" stroke="none" fill={chart.bandReference} isAnimationActive={false} /> : null}
            <Area dataKey="focusBand" stroke="none" fill={chart.band} isAnimationActive={false} />
            {referenceLabel ? (
              <Line dataKey="reference" stroke={chart.reference} strokeWidth={2} dot={{ r: 3, fill: chart.reference, strokeWidth: 0 }} isAnimationActive={false} connectNulls />
            ) : null}
            <Line dataKey="focus" stroke={chart.focus} strokeWidth={2.25} dot={{ r: 3.5, fill: chart.focus, stroke: "#ffffff", strokeWidth: 1.5 }} activeDot={{ r: 5 }} connectNulls />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
