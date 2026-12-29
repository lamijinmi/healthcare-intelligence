/** The label's small parts: footnoted sources, fact rows with their intervals, and status badges. */
import { AlertTriangle, CheckCircle2, CircleDashed, MinusCircle } from "lucide-react";
import { Fragment, type ReactNode } from "react";

import type { SourceCitation } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDate } from "@/lib/format";

/* ------------------------------------------------------------------ Source footnote */

/** "PLACES: Local Data for Better Health, County Data (2025 release)" -> "CDC PLACES County Data". */
export function sourceName({ source, title }: { source: string; title: string }): string {
  if (title.startsWith(source)) return source;
  return `${source} ${title.replace(/\s*\(.*\)\s*$/, "").replace(/\s+-\s+(by .*|Hospital)$/, "").replace(/^PLACES: Local Data for Better Health, /, "PLACES ")}`;
}

export function SourceLabel({ sources, note, className }: { sources?: SourceCitation[]; note?: ReactNode; className?: string }) {
  if (!sources?.length && !note) return null;
  return (
    <footer className={cn("mt-3 flex max-w-[75ch] flex-col gap-1 text-caption leading-snug text-text-muted", className)}>
      {note ? <div>{note}</div> : null}
      {sources?.length ? (
        <p>
          Source:{" "}
          {sources.map((s, i) => (
            <Fragment key={s.key}>
              {i ? "; " : ""}
              <a href={s.landing_page} target="_blank" rel="noopener noreferrer" title={`Dataset ${s.dataset_id}`} className="underline underline-offset-2 hover:text-accent">
                {sourceName(s)}
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
              , updated {fmtDate(s.source_updated_at)}
            </Fragment>
          ))}
          .
        </p>
      ) : null}
    </footer>
  );
}

/* ------------------------------------------------------------------ CI whisker */

/** A range bar: the interval as a line, the estimate as a tick. */
export function CiWhisker({ value, low, high, domain, label }: { value: number; low: number; high: number; domain: [number, number]; label: string }) {
  const [d0, d1] = domain;
  const span = d1 - d0 || 1;
  const x = (v: number) => `${Math.min(100, Math.max(0, ((v - d0) / span) * 100))}%`;
  // Built here from the values so no caller can omit or contradict it.
  const description = `${label}: estimate ${value.toFixed(1)}, 95% confidence interval ${low.toFixed(1)} to ${high.toFixed(1)}`;
  return (
    <div className="relative my-1.5 h-3" role="img" aria-label={description}>
      <div className="absolute top-1/2 h-px w-full bg-grid" />
      <div className="absolute top-1/2 h-1 -translate-y-1/2 bg-pink" style={{ left: x(low), width: `calc(${x(high)} - ${x(low)})` }} />
      <div className="absolute top-0 h-3 w-[3px] -translate-x-1/2 bg-accent" style={{ left: x(value) }} />
    </div>
  );
}

/* ------------------------------------------------------------------ Fact rows */

export function Metric({
  label,
  value,
  detail,
  whisker,
  emphasis = false,
  className,
}: {
  label: string;
  value: ReactNode;
  detail?: ReactNode;
  whisker?: { value: number; low: number; high: number; domain: [number, number] };
  emphasis?: boolean;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0 border-t border-rule py-2", className)}>
      <div className="flex items-baseline justify-between gap-4 font-black tracking-[-0.02em]">
        <p className={emphasis ? "text-xl" : "text-base"}>{label}</p>
        <p className={cn("tabular whitespace-nowrap", emphasis ? "text-4xl leading-none" : "text-xl")}>{value}</p>
      </div>
      {whisker ? <CiWhisker {...whisker} label={label} /> : null}
      {detail ? <p className="text-caption leading-snug text-text-muted">{detail}</p> : null}
    </div>
  );
}

export function MetricRow({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("grid gap-x-10 border-b border-rule md:grid-cols-2", className)}>{children}</div>;
}

/* ------------------------------------------------------------------ Status badge */

const TONE = {
  good: { icon: CheckCircle2, className: "bg-good-soft text-good" },
  critical: { icon: AlertTriangle, className: "bg-critical-soft text-critical" },
  caution: { icon: CircleDashed, className: "bg-caution-soft text-caution" },
  neutral: { icon: MinusCircle, className: "bg-black/[0.06] text-text-muted" },
} as const;

export function StatusBadge({ tone, children }: { tone: keyof typeof TONE; children: ReactNode }) {
  const { icon: Icon, className } = TONE[tone];
  return (
    <span className={cn("inline-flex items-center gap-1 px-1.5 py-0.5 text-[12.5px] leading-tight font-bold", className)}>
      <Icon className="size-3.5 shrink-0" aria-hidden />
      {children}
    </span>
  );
}

const TRIAL_TONES: Record<string, keyof typeof TONE> = {
  RECRUITING: "good",
  NOT_YET_RECRUITING: "caution",
  ENROLLING_BY_INVITATION: "caution",
  ACTIVE_NOT_RECRUITING: "neutral",
  COMPLETED: "neutral",
  TERMINATED: "critical",
  WITHDRAWN: "critical",
  SUSPENDED: "critical",
};

export function TrialStatus({ status, label }: { status: string; label: string }) {
  return <StatusBadge tone={TRIAL_TONES[status] ?? "neutral"}>{label}</StatusBadge>;
}
