"use client";

import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";

import { cn } from "@/lib/cn";

export interface Column<T> {
  key: string;
  header: string;
  /** Value used for sorting (defaults to row[key]). */
  value?: (row: T) => string | number | null | undefined;
  render?: (row: T) => ReactNode;
  numeric?: boolean;
  className?: string;
}

type SortState = { key: string; dir: "asc" | "desc" } | null;

function compare(a: unknown, b: unknown): number {
  const aMissing = a === null || a === undefined || (typeof a === "number" && Number.isNaN(a));
  const bMissing = b === null || b === undefined || (typeof b === "number" && Number.isNaN(b));
  if (aMissing && bMissing) return 0;
  if (aMissing) return 1; // missing values always sort last
  if (bMissing) return -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), "en", { numeric: true, sensitivity: "base" });
}

/** Accessible, sortable table. Headers are buttons; aria-sort reflects the state. */
export function DataTable<T>({
  columns,
  rows,
  caption,
  pageSize = 25,
  onRowSelect,
  rowKey,
  compact = false,
  initialSort = null,
  emptyMessage = "Nothing matches.",
}: {
  columns: Column<T>[];
  rows: T[];
  caption: string;
  pageSize?: number;
  onRowSelect?: (row: T) => void;
  rowKey?: (row: T, index: number) => string;
  compact?: boolean;
  initialSort?: SortState;
  emptyMessage?: string;
}) {
  const [sort, setSort] = useState<SortState>(initialSort);
  const [visible, setVisible] = useState(pageSize);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    const get = col?.value ?? ((row: T) => (row as Record<string, unknown>)[sort.key] as string | number | null);
    const out = [...rows].sort((a, b) => {
      const result = compare(get(a), get(b));
      const missing = get(a) === null || get(a) === undefined || get(b) === null || get(b) === undefined;
      return sort.dir === "asc" || missing ? result : -result;
    });
    return out;
  }, [rows, sort, columns]);

  const toggle = (key: string) =>
    setSort((s) => (s?.key !== key ? { key, dir: "asc" } : s.dir === "asc" ? { key, dir: "desc" } : null));

  const shown = sorted.slice(0, visible);
  return (
    <div className="min-w-0">
      <div className="overflow-x-auto border-y-2 border-rule">
        <table className={cn("w-full border-collapse text-left text-table", compact && "text-[13px]")}>
          <caption className="sr-only">{caption}</caption>
          <thead className="sticky top-0 z-[1] bg-page">
            <tr>
              {columns.map((c) => {
                const active = sort?.key === c.key;
                const Icon = !active ? ArrowUpDown : sort.dir === "asc" ? ArrowUp : ArrowDown;
                return (
                  <th
                    key={c.key}
                    scope="col"
                    aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}
                    className={cn("border-b border-rule px-3 py-2 font-black whitespace-nowrap", c.numeric && "text-right")}
                  >
                    <button
                      type="button"
                      onClick={() => toggle(c.key)}
                      className={cn("inline-flex items-center gap-1 hover:text-text", c.numeric && "flex-row-reverse", active && "text-text")}
                    >
                      {c.header}
                      <Icon className={cn("size-3", !active && "opacity-40")} aria-hidden />
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {shown.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-3 py-6 text-center text-text-muted">
                  {emptyMessage}
                </td>
              </tr>
            ) : (
              shown.map((row, i) => (
                <tr
                  key={rowKey ? rowKey(row, i) : i}
                  className={cn("border-b border-rule bg-page last:border-b-0", onRowSelect && "cursor-pointer hover:bg-pink-soft/50")}
                  onClick={onRowSelect ? () => onRowSelect(row) : undefined}
                >
                  {columns.map((c, ci) => {
                    const content = c.render ? c.render(row) : String((row as Record<string, unknown>)[c.key] ?? "—");
                    return (
                      <td key={c.key} className={cn("px-3 align-top", compact ? "py-1.5" : "py-2", c.numeric && "tabular text-right", c.className)}>
                        {ci === 0 && onRowSelect ? (
                          <button
                            type="button"
                            className="text-left font-bold underline decoration-1 underline-offset-2 hover:text-accent"
                            onClick={(e) => {
                              e.stopPropagation();
                              onRowSelect(row);
                            }}
                          >
                            {content}
                          </button>
                        ) : (
                          content
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      {/* Paging footer only when there is more to show; "Showing 3 of 3" is noise. */}
      {visible < sorted.length ? (
        <div className="mt-2 flex items-center justify-between text-caption text-text-muted">
          <span className="tabular">
            Showing {shown.length.toLocaleString()} of {rows.length.toLocaleString()}
          </span>
          <button type="button" className="font-bold underline underline-offset-2 hover:text-accent" onClick={() => setVisible((v) => v + pageSize * 2)}>
            Show more
          </button>
        </div>
      ) : null}
    </div>
  );
}
