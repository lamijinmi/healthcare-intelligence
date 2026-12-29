"use client";

import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";

import { chart } from "@/lib/chart";

/* ------------------------------------------------------------------ Histogram (focus vs national share) */

export function binShares(focus: number[], national: number[], bins = 24) {
  const all = [...focus, ...national].filter(Number.isFinite);
  if (!all.length) return [];
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  const width = (hi - lo) / bins || 1;
  const make = () => Array.from({ length: bins }, () => 0);
  const f = make();
  const n = make();
  const place = (arr: number[], v: number) => {
    const i = Math.min(bins - 1, Math.max(0, Math.floor((v - lo) / width)));
    arr[i] = (arr[i] ?? 0) + 1;
  };
  focus.forEach((v) => place(f, v));
  national.forEach((v) => place(n, v));
  const digits = width >= 1 ? 0 : width >= 0.1 ? 1 : 2;
  return f.map((count, i) => ({
    start: lo + i * width,
    label: (lo + (i + 0.5) * width).toFixed(digits),
    focus: focus.length ? (count / focus.length) * 100 : 0,
    national: national.length ? ((n[i] ?? 0) / national.length) * 100 : 0,
  }));
}

export function ShareHistogram({
  focus,
  national,
  focusLabel,
  xLabel,
  nationalMedian,
  height = 260,
}: {
  focus: number[];
  national: number[];
  focusLabel: string;
  xLabel: string;
  nationalMedian?: number | null;
  height?: number;
}) {
  const data = binShares(focus, national);
  const medianBin = nationalMedian == null ? undefined : data.find((d, i) => nationalMedian >= d.start && (i === data.length - 1 || nationalMedian < (data[i + 1]?.start ?? Infinity)))?.label;
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-4 text-caption text-text-muted" aria-hidden>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5" style={{ background: chart.focus }} />
          {focusLabel}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5" style={{ background: chart.context }} />
          All U.S. hospitals
        </span>
      </div>
      <div style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} barGap={1} barCategoryGap="12%" margin={{ top: 22, right: 8, bottom: 18, left: -12 }}>
            <CartesianGrid stroke={chart.grid} vertical={false} />
            <XAxis dataKey="label" tick={{ fill: chart.text, fontSize: 10.5 }} tickLine={false} axisLine={{ stroke: chart.axis }} interval="preserveStartEnd" minTickGap={18} label={{ value: xLabel, position: "insideBottom", offset: -12, fill: chart.text, fontSize: 11 }} />
            <YAxis tick={{ fill: chart.text, fontSize: 11 }} tickLine={false} axisLine={false} unit="%" width={44} />
            <Tooltip
              cursor={{ fill: "rgba(168,18,74,0.08)" }}
              contentStyle={{ background: "#000000", border: "none", borderRadius: 0, color: "#ffffff", fontSize: 12 }}
              labelStyle={{ color: "#d4d4d4" }}
              formatter={(v, name) => [`${Number(v ?? 0).toFixed(1)}% of hospitals`, name === "focus" ? focusLabel : "All U.S. hospitals"]}
              labelFormatter={(l) => `Score ≈ ${String(l ?? "")}`}
            />
            {medianBin ? <ReferenceLine x={medianBin} stroke={chart.reference} strokeWidth={1.5} label={{ value: "U.S. median", position: "top", fill: chart.reference, fontSize: 10.5 }} /> : null}
            <Bar dataKey="national" fill={chart.context} isAnimationActive={false} />
            <Bar dataKey="focus" fill={chart.focus} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Counts by year */

/** Counts per integer year; missing years in the span are shown as zero so gaps read as gaps. */
export function YearColumns({ years, label, valueLabel, height = 220 }: { years: number[]; label: string; valueLabel: string; height?: number }) {
  const valid = years.filter(Number.isFinite);
  if (!valid.length) return null;
  const lo = Math.min(...valid);
  const hi = Math.max(...valid);
  const counts = new Map<number, number>();
  valid.forEach((y) => counts.set(y, (counts.get(y) ?? 0) + 1));
  const data = Array.from({ length: hi - lo + 1 }, (_, i) => ({ year: lo + i, count: counts.get(lo + i) ?? 0 }));
  return (
    <div style={{ height }} role="img" aria-label={`${label}: ${data.filter((d) => d.count).length} years from ${lo} to ${hi}`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} barCategoryGap="14%" margin={{ top: 6, right: 8, bottom: 0, left: -18 }}>
          <CartesianGrid stroke={chart.grid} vertical={false} />
          <XAxis dataKey="year" tick={{ fill: chart.text, fontSize: 10.5 }} tickLine={false} axisLine={{ stroke: chart.axis }} interval="preserveStartEnd" minTickGap={16} />
          <YAxis allowDecimals={false} tick={{ fill: chart.text, fontSize: 11 }} tickLine={false} axisLine={false} width={44} />
          <Tooltip
            cursor={{ fill: "rgba(168,18,74,0.08)" }}
            contentStyle={{ background: "#000000", border: "none", borderRadius: 0, color: "#ffffff", fontSize: 12 }}
            labelStyle={{ color: "#d4d4d4" }}
            formatter={(v) => [Number(v ?? 0).toLocaleString("en-US"), valueLabel]}
          />
          <Bar dataKey="count" fill={chart.focus} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/* ------------------------------------------------------------------ Scatter */

/** 1-2-5 ticks spanning [min, max] for a log axis (min must be > 0). */
export function logScaleTicks(min: number, max: number): number[] {
  const lo = Math.max(min, 1e-9);
  const ticks: number[] = [];
  for (let p = Math.floor(Math.log10(lo)); p <= Math.ceil(Math.log10(Math.max(max, lo))); p += 1) {
    for (const m of [1, 2, 5]) ticks.push(m * 10 ** p);
  }
  const first = ticks.findLastIndex((t) => t <= lo);
  const last = ticks.findIndex((t) => t >= max);
  return ticks.slice(Math.max(0, first), last === -1 ? ticks.length : last + 1);
}

export interface ScatterPoint {
  x: number;
  y: number;
  label: string;
}

export function ScatterPlot({
  points,
  xLabel,
  yLabel,
  diagonal = false,
  height = 320,
  xLog = false,
  xFormat,
  yFormat,
}: {
  points: ScatterPoint[];
  xLabel: string;
  yLabel: string;
  diagonal?: boolean;
  height?: number;
  xLog?: boolean;
  xFormat?: (v: number) => string;
  yFormat?: (v: number) => string;
}) {
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const lo = Math.min(...xs, ...(diagonal ? ys : []));
  const hi = Math.max(...xs, ...(diagonal ? ys : []));
  const logTicks = xLog ? logScaleTicks(Math.min(...xs), Math.max(...xs)) : undefined;
  const fx = xFormat ?? ((v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 2 }));
  const fy = yFormat ?? ((v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 2 }));
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <ScatterChart margin={{ top: 8, right: 12, bottom: 22, left: 4 }}>
          <CartesianGrid stroke={chart.grid} />
          <XAxis
            type="number"
            dataKey="x"
            name={xLabel}
            scale={xLog ? "log" : "auto"}
            domain={logTicks ? [logTicks[0] as number, logTicks[logTicks.length - 1] as number] : diagonal ? [lo, hi] : ["auto", "auto"]}
            ticks={logTicks}
            tickFormatter={(v: number) => fx(v)}
            tick={{ fill: chart.text, fontSize: 11 }}
            tickLine={false}
            axisLine={{ stroke: chart.axis }}
            label={{ value: xLabel, position: "insideBottom", offset: -14, fill: chart.text, fontSize: 11 }}
          />
          <YAxis
            type="number"
            dataKey="y"
            name={yLabel}
            domain={diagonal ? [lo, hi] : ["auto", "auto"]}
            tickFormatter={(v: number) => fy(v)}
            width={64}
            tick={{ fill: chart.text, fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            label={{ value: yLabel, angle: -90, position: "insideLeft", fill: chart.text, fontSize: 11, dy: 40, dx: -2 }}
          />
          <ZAxis range={[28, 28]} />
          {diagonal ? <ReferenceLine segment={[{ x: lo, y: lo }, { x: hi, y: hi }]} stroke={chart.axis} strokeWidth={1.5} ifOverflow="extendDomain" /> : null}
          <Tooltip
            cursor={{ strokeDasharray: "0", stroke: chart.axis }}
            content={({ active, payload }) => {
              const p = payload?.[0]?.payload as ScatterPoint | undefined;
              if (!active || !p) return null;
              return (
                <div className="bg-ink px-2.5 py-1.5 text-caption text-on-ink">
                  <p className="font-semibold">{p.label}</p>
                  <p className="tabular text-on-ink-muted">
                    {xLabel}: {fx(p.x)}
                  </p>
                  <p className="tabular text-on-ink-muted">
                    {yLabel}: {fy(p.y)}
                  </p>
                </div>
              );
            }}
          />
          <Scatter data={points} fill={chart.focus} fillOpacity={0.72} stroke="#ffffff" strokeWidth={1} />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
