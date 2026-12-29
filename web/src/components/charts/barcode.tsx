"use client";

import { useMemo, useRef, useState } from "react";

import { chart } from "@/lib/chart";
import { cn } from "@/lib/cn";

export interface BarcodeRow {
  id: string;
  label: string;
  group: string;
  value: number;
}

const WIDTH = 1000;

function niceTicks(min: number, max: number, count = 5): number[] {
  const span = max - min || 1;
  const step0 = span / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? step0;
  const start = Math.ceil(min / step) * step;
  const out: number[] = [];
  for (let v = start; v <= max + 1e-9; v += step) out.push(Number(v.toFixed(6)));
  return out;
}

/** One line per county at its rate. The state in focus is drawn full height; the U.S. rate is marked. */
export function CountyBarcode({
  rows,
  focusGroup,
  reference,
  unit = "%",
  height = 120,
  label,
  className,
}: {
  rows: BarcodeRow[];
  focusGroup?: string | null;
  reference?: { value: number; label: string } | null;
  unit?: string;
  height?: number;
  label: string;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  // Container width is captured with the pointer position so render never reads the ref.
  const [hover, setHover] = useState<{ row: BarcodeRow; x: number; width: number } | null>(null);

  const { sorted, min, max, ticks, median } = useMemo(() => {
    const s = [...rows].filter((r) => Number.isFinite(r.value)).sort((a, b) => a.value - b.value);
    const lo = s[0]?.value ?? 0;
    const hi = s[s.length - 1]?.value ?? 1;
    const pad = (hi - lo) * 0.02 || 0.5;
    const mid = s.length ? (s[Math.floor((s.length - 1) / 2)]?.value ?? 0) : 0;
    return { sorted: s, min: lo - pad, max: hi + pad, ticks: niceTicks(lo, hi), median: mid };
  }, [rows]);

  const x = (v: number) => ((v - min) / (max - min || 1)) * WIDTH;
  const plotH = height - 22;
  const focusCount = focusGroup ? sorted.filter((r) => r.group === focusGroup).length : 0;

  const onMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const box = ref.current?.getBoundingClientRect();
    if (!box || !sorted.length) return;
    const ratio = (event.clientX - box.left) / box.width;
    const target = min + ratio * (max - min);
    let lo = 0;
    let hi = sorted.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if ((sorted[mid]?.value ?? 0) < target) lo = mid + 1;
      else hi = mid;
    }
    // Prefer a focus-group tick when one is within reach of the pointer.
    const nearby = sorted.slice(Math.max(0, lo - 6), lo + 6);
    const pick = (focusGroup && nearby.find((r) => r.group === focusGroup)) || sorted[lo];
    if (pick) setHover({ row: pick, x: (x(pick.value) / WIDTH) * box.width, width: box.width });
  };

  const summary = sorted.length
    ? `${label}: ${sorted.length} units from ${sorted[0]?.value.toFixed(1)}${unit} to ${sorted[sorted.length - 1]?.value.toFixed(1)}${unit}, median ${median.toFixed(1)}${unit}.${focusGroup ? ` ${focusCount} highlighted units in ${focusGroup}.` : ""}`
    : `${label}: no data.`;

  return (
    <div className={cn("relative select-none", className)}>
      <div
        ref={ref}
        className="relative cursor-crosshair touch-none"
        style={{ height }}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        <svg viewBox={`0 0 ${WIDTH} ${height}`} preserveAspectRatio="none" className="absolute inset-0 h-full w-full" role="img" aria-label={summary}>
          {sorted.map((r) => {
            const isFocus = !!focusGroup && r.group === focusGroup;
            return (
              <line
                key={r.id}
                x1={0}
                x2={0}
                y1={isFocus ? 0 : plotH * 0.38}
                y2={plotH}
                stroke={isFocus ? chart.focus : chart.context}
                strokeOpacity={isFocus ? 0.95 : 0.5}
                strokeWidth={isFocus ? 1.6 : 1}
                vectorEffect="non-scaling-stroke"
                style={{ transform: `translateX(${x(r.value)}px)`, transition: "transform var(--duration-slow) var(--ease-precise)" }}
              />
            );
          })}
          {reference ? (
            <line x1={x(reference.value)} x2={x(reference.value)} y1={0} y2={plotH} stroke={chart.reference} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
          ) : null}
          <line x1={0} x2={WIDTH} y1={plotH} y2={plotH} stroke={chart.text} strokeOpacity={0.5} vectorEffect="non-scaling-stroke" />
        </svg>
        {/* Axis labels as HTML so text never stretches with the SVG */}
        {ticks.map((t) => (
          <span
            key={t}
            className="tabular absolute bottom-0 -translate-x-1/2 text-[11px]"
            style={{ left: `${(x(t) / WIDTH) * 100}%`, color: chart.text }}
            aria-hidden
          >
            {t}
            {unit}
          </span>
        ))}
        {reference ? (
          <span
            className={cn(
              "tabular absolute top-0 ml-1 px-1 text-[11px] font-bold whitespace-nowrap",
              "bg-page/90 text-reference",
            )}
            style={{ left: `${(x(reference.value) / WIDTH) * 100}%` }}
            aria-hidden
          >
            {reference.label}
          </span>
        ) : null}
        {hover ? (
          <div
            className={cn(
              "pointer-events-none absolute z-10 -translate-x-1/2 px-2.5 py-1.5 text-caption whitespace-nowrap",
              "bg-ink text-on-ink",
            )}
            style={{ left: Math.min(Math.max(hover.x, 80), hover.width - 80), top: -40 }}
            role="status"
          >
            <span className="font-semibold">{hover.row.label}</span>
            <span className={cn("mx-1.5", "text-on-ink-muted")}>{hover.row.group}</span>
            <span className="tabular">
              {hover.row.value.toFixed(1)}
              {unit}
            </span>
          </div>
        ) : null}
      </div>
      <p className="sr-only">{summary}</p>
    </div>
  );
}
