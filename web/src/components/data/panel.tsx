"use client";

import { AlertCircle, Download, FileSpreadsheet, FlaskConical, RotateCw, Table2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/controls";
import { ApiRequestError, downloadExport, type ExportRequest, type SourceCitation } from "@/lib/api";
import { cn } from "@/lib/cn";

import { DataTable, type Column } from "./table";
import { SourceLabel } from "./record";

/* ------------------------------------------------------------------ Page header */

export function PageHeader({ title, lede, actions }: { title: string; lede?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-col gap-4 border-b-[12px] border-ink pb-5 lg:flex-row lg:items-end lg:justify-between">
      <div className="max-w-[44rem]">
        <h1 className="text-title leading-none">{title}</h1>
        {lede ? <p className="mt-3 text-lede leading-normal">{lede}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-end gap-3">{actions}</div> : null}
    </header>
  );
}

/* ------------------------------------------------------------------ Section */

export function Section({ title, description, actions, children, className }: { title: string; description?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("mt-12 border-t-[6px] border-ink pt-3 [header+&]:mt-4 [header+&]:border-t-0", className)} aria-label={title}>
      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div className="max-w-[44rem]">
          <h2 className="text-[1.625rem] leading-tight">{title}</h2>
          {description ? <p className="mt-1 text-sm">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}

/* ------------------------------------------------------------------ Figure: chart with table twin */

export function Figure<T>({
  title,
  subtitle,
  children,
  table,
  sources,
  note,
  dimmed = false,
  className,
  actions,
  exploratory = false,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  table?: { columns: Column<T>[]; rows: T[]; caption?: string };
  sources?: SourceCitation[];
  note?: ReactNode;
  dimmed?: boolean;
  className?: string;
  actions?: ReactNode;
  /** Correlations and models: marked so nobody mistakes them for published statistics. */
  exploratory?: boolean;
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <figure className={cn("flex min-w-0 flex-col border-t border-rule pt-2.5", className)}>
      <div className="flex items-start justify-between gap-3">
        <figcaption className="min-w-0">
          <p className="text-[17px] leading-snug font-black tracking-[-0.015em]">{title}</p>
          {subtitle ? <p className="text-caption text-text-muted">{subtitle}</p> : null}
          {exploratory ? (
            <p className="mt-1 inline-flex items-center gap-1 text-caption font-bold text-caution">
              <FlaskConical className="size-3.5 shrink-0" aria-hidden />
              Exploratory: shows a pattern, not a cause.
            </p>
          ) : null}
        </figcaption>
        <div className="flex shrink-0 items-center gap-1">
          {actions}
          {table ? (
            <Button variant="ghost" size="sm" aria-pressed={showTable} onClick={() => setShowTable((v) => !v)}>
              <Table2 aria-hidden />
              {showTable ? "Chart" : "Table"}
            </Button>
          ) : null}
        </div>
      </div>
      <div className={cn("mt-3 min-h-0 flex-1", dimmed && "opacity-55")} aria-busy={dimmed || undefined}>
        {showTable && table ? <DataTable columns={table.columns} rows={table.rows} caption={table.caption ?? title} pageSize={12} compact /> : children}
      </div>
      <SourceLabel sources={sources} note={note} />
    </figure>
  );
}

/* ------------------------------------------------------------------ Export controls */

export function ExportButtons({ request, label = "Export" }: { request: () => ExportRequest; label?: string }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (format: "csv" | "xlsx") => {
    setBusy(format);
    setError(null);
    try {
      await downloadExport(format, request());
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.guidance : "Export failed.");
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="flex items-center gap-1.5" role="group" aria-label={label}>
      <Button size="sm" onClick={() => run("csv")} disabled={busy !== null}>
        <Download aria-hidden />
        {busy === "csv" ? "Preparing…" : "CSV"}
      </Button>
      <Button size="sm" onClick={() => run("xlsx")} disabled={busy !== null}>
        <FileSpreadsheet aria-hidden />
        {busy === "xlsx" ? "Preparing…" : "Excel"}
      </Button>
      {error ? (
        <span role="alert" className="text-caption text-critical">
          {error}
        </span>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ States */

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 bg-pink-soft px-5 py-5">
      <div>
        <p className="font-black">{title}</p>
        {children ? <div className="mt-1 max-w-prose text-sm">{children}</div> : null}
      </div>
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: ApiRequestError; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 bg-critical-soft px-5 py-5">
      <p className="flex items-center gap-2 font-black text-critical">
        <AlertCircle className="size-4" aria-hidden />
        {error.status === 0 ? "The data service didn’t answer" : "This didn’t load"}
      </p>
      <p className="max-w-prose text-sm text-text">{error.guidance}</p>
      {onRetry ? (
        <Button size="sm" onClick={onRetry}>
          <RotateCw aria-hidden />
          Retry
        </Button>
      ) : null}
    </div>
  );
}

export function LoadingBlock({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-3", className)} aria-busy="true" aria-live="polite">
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className={cn("h-4", i === 0 ? "w-2/5" : i % 2 ? "w-full" : "w-4/5")} />
      ))}
    </div>
  );
}
