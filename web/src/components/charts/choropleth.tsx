"use client";

import { geoAlbersUsa, geoPath } from "d3-geo";
import { useMemo, useRef, useState } from "react";

import { chart, quantileScale } from "@/lib/chart";
import { cn } from "@/lib/cn";
import type { GeoJson } from "@/lib/types";

const W = 960;

/**
 * SVG choropleth (d3-geo, Albers USA). Values are keyed by GEOID (2-digit state
 * or 5-digit county FIPS) — joins never use names. Colors use quantile bins of a
 * single-hue ramp; missing values get their own legend entry.
 */
export function Choropleth({
  geojson,
  values,
  format,
  label,
  height = 520,
  highlight,
  onSelect,
  legendTitle,
  className,
}: {
  geojson: GeoJson;
  values: Map<string, number | null>;
  format: (v: number) => string;
  label: string;
  height?: number;
  highlight?: string | null;
  onSelect?: (geoid: string) => void;
  legendTitle: string;
  className?: string;
}) {
  const wrap = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<{ name: string; value: number | null; x: number; y: number } | null>(null);
  const H = Math.round((height / 520) * 600);

  const { paths, scale } = useMemo(() => {
    const projection = geoAlbersUsa().fitExtent(
      [
        [8, 8],
        [W - 8, H - 8],
      ],
      geojson as unknown as GeoJSON.FeatureCollection,
    );
    const path = geoPath(projection);
    const nums = Array.from(values.values()).filter((v): v is number => typeof v === "number" && Number.isFinite(v));
    const s = quantileScale(nums);
    const out = geojson.features
      .map((f) => ({ id: f.properties.GEOID, name: f.properties.NAME, d: path(f as unknown as GeoJSON.Feature) }))
      .filter((p): p is { id: string; name: string; d: string } => !!p.d);
    return { paths: out, scale: s };
  }, [geojson, values, H]);

  const missing = paths.filter((p) => values.get(p.id) == null).length;

  return (
    <div className={cn("relative", className)}>
      <div ref={wrap} className="relative" onPointerLeave={() => setHover(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={label}>
          <g>
            {paths.map((p) => {
              const v = values.get(p.id) ?? null;
              return (
                <path
                  key={p.id}
                  d={p.d}
                  fill={scale.color(v)}
                  stroke="#ffffff"
                  strokeWidth={0.6}
                  vectorEffect="non-scaling-stroke"
                  className={cn("transition-[fill] duration-(--duration-base)", onSelect && "cursor-pointer hover:opacity-80")}
                  onPointerMove={(e) => {
                    const box = wrap.current?.getBoundingClientRect();
                    if (box) setHover({ name: p.name, value: v, x: e.clientX - box.left, y: e.clientY - box.top });
                  }}
                  onClick={onSelect ? () => onSelect(p.id) : undefined}
                />
              );
            })}
            {/* Drawn last, with a white halo, so neighbors and dark shades can't hide the outline. */}
            {paths
              .filter((p) => p.id === highlight)
              .flatMap((p) => [
                <path key="halo" d={p.d} fill="none" stroke="#ffffff" strokeWidth={6} vectorEffect="non-scaling-stroke" pointerEvents="none" />,
                <path key="outline" d={p.d} fill="none" stroke="#000000" strokeWidth={2.5} vectorEffect="non-scaling-stroke" pointerEvents="none" />,
              ])}
          </g>
        </svg>
        {hover ? (
          <div
            className="pointer-events-none absolute z-10 bg-ink px-2.5 py-1.5 text-caption whitespace-nowrap text-on-ink"
            style={{ left: hover.x + 12, top: hover.y - 36 }}
            role="status"
          >
            <span className="font-semibold">{hover.name}</span>
            <span className="tabular ml-2">{hover.value == null ? "Not published" : format(hover.value)}</span>
          </div>
        ) : null}
      </div>
      <Legend title={legendTitle} breaks={scale.breaks} min={scale.min} max={scale.max} format={format} missing={missing} />
    </div>
  );
}

function Legend({
  title,
  breaks,
  min,
  max,
  format,
  missing,
}: {
  title: string;
  breaks: number[];
  min?: number;
  max?: number;
  format: (v: number) => string;
  missing: number;
}) {
  if (min === undefined || max === undefined) return null;
  return (
    <div className="mt-2 flex flex-wrap items-end gap-x-4 gap-y-2 text-[11px] text-text-muted">
      <div>
        <p className="mb-1 font-bold text-text">{title}</p>
        <div className="flex">
          {chart.sequential.map((c, i) => (
            <span key={c} className="h-2.5 w-7  " style={{ background: c }} title={i === 0 ? `below ${format(breaks[0] ?? min)}` : undefined} />
          ))}
        </div>
        <div className="tabular mt-0.5 flex justify-between">
          <span>{format(min)}</span>
          <span>{format(breaks[Math.floor(breaks.length / 2)] ?? (min + max) / 2)}</span>
          <span>{format(max)}</span>
        </div>
      </div>
      {missing ? (
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-4" style={{ background: chart.status.missing }} />
          Not published ({missing})
        </span>
      ) : null}
      <span>Each shade covers the same number of places.</span>
    </div>
  );
}
