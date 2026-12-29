/** HTML-first charts: ranked intervals, bar lists, correlation grid. Text stays selectable and readable. */
import { cn } from "@/lib/cn";
import { chart, textOn } from "@/lib/chart";
import { fmtNum } from "@/lib/format";

/* ------------------------------------------------------------------ Ranked intervals */

export interface RangeRow {
  id: string;
  label: string;
  value: number;
  low?: number | null;
  high?: number | null;
  emphasis?: boolean;
}

export function RangeDots({ rows, unit = "%", label, domain }: { rows: RangeRow[]; unit?: string; label: string; domain?: [number, number] }) {
  const all = rows.flatMap((r) => [r.value, r.low ?? r.value, r.high ?? r.value]);
  const lo = domain?.[0] ?? Math.min(...all);
  const hi = domain?.[1] ?? Math.max(...all);
  const pct = (v: number) => `${((v - lo) / (hi - lo || 1)) * 100}%`;
  return (
    <ol className="flex flex-col" aria-label={label}>
      {rows.map((r) => (
        <li key={r.id} className="grid grid-cols-[minmax(6rem,9rem)_1fr_3.5rem] items-center gap-3 py-[3px] text-caption">
          <span className={cn("truncate", r.emphasis ? "font-semibold text-text" : "text-text-muted")} title={r.label}>
            {r.label}
          </span>
          <span className="relative h-3" aria-hidden>
            <span className="absolute top-1/2 h-px w-full -translate-y-1/2 bg-grid" />
            {r.low != null && r.high != null ? (
              <span className="absolute top-1/2 h-[3px] -translate-y-1/2 rounded-full" style={{ left: pct(r.low), width: `calc(${pct(r.high)} - ${pct(r.low)})`, background: r.emphasis ? chart.band : "rgba(0,0,0,0.2)" }} />
            ) : null}
            <span
              className="absolute top-1/2 size-2 -translate-x-1/2 -translate-y-1/2 rounded-full"
              style={{ left: pct(r.value), background: r.emphasis ? chart.focus : chart.reference }}
            />
          </span>
          <span className="tabular text-right text-text">
            {r.value.toFixed(1)}
            {unit}
            <span className="sr-only">{r.low != null && r.high != null ? `, 95% CI ${r.low.toFixed(1)} to ${r.high.toFixed(1)}` : ""}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

/* ------------------------------------------------------------------ Bar list */

export interface BarRow {
  id: string;
  label: string;
  value: number;
  color?: string;
  annotation?: string;
}

export function BarList({
  rows,
  label,
  format = (v) => v.toLocaleString("en-US"),
  max,
  labelWidth = "12rem",
}: {
  rows: BarRow[];
  label: string;
  format?: (v: number) => string;
  max?: number;
  /** Upper bound of the label column; raise it when labels carry meaning that truncation would hide. */
  labelWidth?: string;
}) {
  const top = max ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="grid gap-x-3 gap-y-1.5" style={{ gridTemplateColumns: `minmax(7rem, ${labelWidth}) 1fr auto` }} aria-label={label}>
      {rows.map((r) => (
        <li key={r.id} className="col-span-full grid grid-cols-subgrid items-center text-caption">
          <span className="truncate text-text" title={r.label}>
            {r.label}
          </span>
          <span className="h-2.5" aria-hidden style={{ width: `${Math.max(1.5, (r.value / top) * 100)}%`, background: r.color ?? chart.focus }} />
          <span className="tabular text-right text-text">
            {format(r.value)}
            {r.annotation ? <span className="ml-1 inline-block text-text-muted">{r.annotation}</span> : null}
          </span>
        </li>
      ))}
    </ul>
  );
}

/* ------------------------------------------------------------------ Correlation grid */

/** Blue for negative, pink for positive, light gray at zero. */
function diverging(r: number | null): [number, number, number] {
  if (r == null || Number.isNaN(r)) return [236, 236, 236];
  const t = Math.min(1, Math.abs(r));
  const end = r >= 0 ? [168, 18, 74] : [20, 76, 156];
  return [242, 242, 242].map((v, i) => Math.round(v + ((end[i] as number) - v) * t)) as [number, number, number];
}

export function CorrelationGrid({
  variables,
  labels,
  matrix,
  onSelect,
  selected,
}: {
  variables: string[];
  labels: Record<string, string>;
  matrix: (number | null)[][];
  /** When given, off-diagonal cells become buttons that pick a variable pair. */
  onSelect?: (a: string, b: string) => void;
  selected?: [string, string] | null;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-0.5 text-[11.5px]">
        <caption className="sr-only">Correlation matrix (pairwise complete observations)</caption>
        <thead>
          <tr>
            <th scope="col" className="sr-only">
              Variable
            </th>
            {variables.map((v) => (
              // The rotated label is absolutely positioned so its length never widens the column.
              <th key={v} scope="col" className="relative h-32 w-12 min-w-12 max-w-12 align-bottom font-bold text-text-muted">
                <span className="absolute bottom-1.5 left-1/2 block max-w-40 origin-bottom-left -rotate-45 truncate whitespace-nowrap" title={labels[v] ?? v}>
                  {labels[v] ?? v}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {variables.map((row, i) => (
            <tr key={row}>
              <th scope="row" className="max-w-28 truncate pr-2 text-right font-bold text-text-muted sm:max-w-44" title={labels[row]}>
                {labels[row] ?? row}
              </th>
              {variables.map((col, j) => {
                const r = matrix[i]?.[j] ?? null;
                const fill = diverging(r);
                const text = fmtNum(r, 2);
                const isSelected = !!selected && ((selected[0] === row && selected[1] === col) || (selected[0] === col && selected[1] === row));
                return (
                  <td
                    key={col}
                    className={cn("tabular h-10 w-12 p-0 text-center", isSelected && "outline-2 -outline-offset-2 outline-ink")}
                    style={{ background: `rgb(${fill.join(",")})`, color: textOn(fill) }}
                  >
                    {onSelect && i !== j && r != null ? (
                      <button
                        type="button"
                        onClick={() => onSelect(row, col)}
                        aria-pressed={isSelected}
                        aria-label={`${labels[row] ?? row} and ${labels[col] ?? col}: r = ${text}. Show scatter plot.`}
                        className="tabular h-full w-full hover:outline-2 hover:-outline-offset-2 hover:outline-ink/50"
                      >
                        {text}
                      </button>
                    ) : (
                      text
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {variables.length > 4 ? <p className="mt-2 text-[11px] text-text-muted sm:hidden">Swipe sideways to see every column.</p> : null}
      <div className="mt-3 flex items-center gap-2 text-[11px] text-text-muted" aria-hidden>
        <span>−1</span>
        <span className="h-2 w-40" style={{ background: "linear-gradient(90deg, rgb(20,76,156), rgb(242,242,242), rgb(168,18,74))" }} />
        <span>+1</span>
      </div>
    </div>
  );
}
