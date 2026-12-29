"use client";

import { Command } from "cmdk";
import { CornerDownLeft, Menu, MapPin, RefreshCw, Search } from "lucide-react";
import { Dialog } from "radix-ui";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal, Select, Sheet, useReturnFocus } from "@/components/ui/controls";
import { apiGet, apiPost, ApiRequestError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { STATES } from "@/lib/geo";
import { useGeo, withGeo } from "@/lib/geo-context";
import type { PlacesMeasure, SourceRecord, SourceUpdates } from "@/lib/types";
import { clearApiCache, useApi } from "@/lib/use-api";

import { NAV } from "./nav";
import { useReadOnly } from "./needs-data";
import { NavLinks } from "./rail";
import { Wordmark } from "./wordmark";

const GEO_OPTIONS = [
  { value: "US", label: "United States (national)" },
  ...STATES.map((s) => ({ value: s.abbr, label: `${s.name} (${s.abbr})` })),
];

/* ------------------------------------------------------------------ Command palette */

function CommandSearch({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const router = useRouter();
  const { geo, setGeo } = useGeo();
  const measures = useApi<PlacesMeasure[]>(open ? "places/measures" : null, (s) => apiGet("/api/places/measures", undefined, s));
  const go = (href: string) => {
    onOpenChange(false);
    router.push(href);
  };
  const returnFocus = useReturnFocus();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/45" />
        <Dialog.Content
          {...returnFocus}
          aria-describedby={undefined}
          className="fixed top-[14vh] left-1/2 z-50 w-[min(38rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden border-2 border-ink bg-page"
        >
          <Dialog.Title className="sr-only">Search</Dialog.Title>
          <Command label="Search">
            <div className="flex items-center gap-2 border-b border-rule px-4">
              <Search className="size-4 text-text-muted" aria-hidden />
              <Command.Input placeholder="Jump to a screen, state or measure…" className="h-12 flex-1 bg-transparent text-[15px] text-text outline-none placeholder:text-text-muted" />
              <kbd className="border border-rule px-1.5 text-[11px] text-text-muted">Esc</kbd>
            </div>
            <Command.List className="max-h-[22rem] overflow-y-auto p-2 text-sm">
              <Command.Empty className="px-3 py-6 text-center text-text-muted">No match. Try a state name or a measure such as “obesity”.</Command.Empty>
              <Command.Group heading="Screens" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:font-black">
                {NAV.map((item) => (
                  <Command.Item key={item.href} value={`${item.label} ${item.description}`} onSelect={() => go(withGeo(item.href, geo))} className="flex cursor-default items-center gap-2.5 px-2 py-2 aria-selected:bg-pink-soft">
                    <item.icon className="size-4 text-text-muted" aria-hidden />
                    <span className="text-text">{item.label}</span>
                    <span className="ml-auto truncate text-caption text-text-muted">{item.description}</span>
                  </Command.Item>
                ))}
              </Command.Group>
              <Command.Group heading="States" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:font-black">
                {GEO_OPTIONS.map((o) => (
                  <Command.Item
                    key={o.value}
                    value={`state ${o.label}`}
                    onSelect={() => {
                      setGeo(o.value);
                      onOpenChange(false);
                    }}
                    className="flex cursor-default items-center gap-2.5 px-2 py-1.5 aria-selected:bg-pink-soft"
                  >
                    <MapPin className="size-4 text-text-muted" aria-hidden />
                    <span className="text-text">{o.label}</span>
                  </Command.Item>
                ))}
              </Command.Group>
              {measures.data?.data.length ? (
                <Command.Group heading="CDC PLACES measures" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:font-black">
                  {measures.data.data.map((m) => (
                    <Command.Item
                      key={m.measure_id}
                      value={`measure ${m.short_name} ${m.measure}`}
                      onSelect={() => go(`${withGeo("/workspace/public-health", geo)}&measure=${m.measure_id}`)}
                      className="flex cursor-default items-center gap-2.5 px-2 py-1.5 aria-selected:bg-pink-soft"
                    >
                      <span className="text-text">{m.short_name}</span>
                      <span className="ml-auto text-caption text-text-muted">{m.category}</span>
                    </Command.Item>
                  ))}
                </Command.Group>
              ) : null}
            </Command.List>
            <div className="flex items-center gap-1.5 border-t border-rule px-4 py-2 text-[11px] text-text-muted">
              <CornerDownLeft className="size-3" aria-hidden /> to open · ↑↓ to move
            </div>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/* ------------------------------------------------------------------ Refresh */

interface RefreshJob {
  id: string;
  status: "running" | "succeeded" | "failed";
  messages: string[];
  results: { dataset: string; status: string; loaded: number; message: string }[];
}

const GROUPS = [
  { key: "cdc", label: "CDC: county estimates and state chronic disease indicators" },
  { key: "cms", label: "CMS: hospitals, quality measures, Medicare spending" },
  { key: "ctgov", label: "ClinicalTrials.gov: the default searches" },
] as const;

function RefreshDialog({ open, onOpenChange, onDone, newer }: { open: boolean; onOpenChange: (v: boolean) => void; onDone: () => void; newer: SourceRecord[] }) {
  const [groups, setGroups] = useState<string[]>(["cdc", "cms"]);
  const [job, setJob] = useState<RefreshJob | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!job || job.status !== "running") return;
    const timer = window.setInterval(async () => {
      try {
        const res = await apiGet<RefreshJob>(`/api/refresh/${job.id}`);
        setJob(res.data);
        if (res.data.status !== "running") onDone();
      } catch (err) {
        setError(err instanceof ApiRequestError ? err.guidance : "Lost contact with the refresh job.");
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [job, onDone]);

  const start = async () => {
    setError(null);
    try {
      const res = await apiPost<RefreshJob>("/api/refresh", { groups });
      setJob(res.data);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.guidance : "Could not start the refresh.");
    }
  };

  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Refresh data" description="Download everything again. If a source is down, you keep the copy you have.">
      {!job ? (
        <fieldset className="flex flex-col gap-2.5">
          <legend className="sr-only">Sources to refresh</legend>
          {newer.length ? (
            <div className="mb-1 bg-caution-soft px-3 py-2 text-sm">
              <p className="font-bold">Newer versions are out:</p>
              <ul className="list-disc pl-5">
                {newer.map((s) => (
                  <li key={s.key}>
                    {s.source} {s.title}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {GROUPS.map((g) => (
            <label key={g.key} className="flex items-start gap-2.5 text-sm text-text">
              <input
                type="checkbox"
                className="mt-0.5 size-4 accent-[var(--color-accent)]"
                checked={groups.includes(g.key)}
                onChange={(e) => setGroups((cur) => (e.target.checked ? [...cur, g.key] : cur.filter((k) => k !== g.key)))}
              />
              {g.label}
            </label>
          ))}
          <p className="mt-1 text-caption text-text-muted">CDC and CMS together are about 450,000 rows and take 5 to 8 minutes.</p>
          <div className="mt-3 flex justify-end">
            <Button variant="primary" onClick={start} disabled={!groups.length}>
              <RefreshCw aria-hidden /> Start refresh
            </Button>
          </div>
        </fieldset>
      ) : (
        <div aria-live="polite">
          <p className="text-sm font-bold text-text">
            {job.status === "running" ? "Refreshing…" : job.status === "succeeded" ? "Done" : "Some sources failed, so you still have their previous copies"}
          </p>
          {/* A reversed column stays scrolled to its newest line. */}
          <div className="mt-3 flex max-h-56 flex-col-reverse overflow-y-auto border border-rule p-3 font-mono text-[12px] leading-relaxed">
            <ol>
              {job.messages.map((m, i) => (
                <li key={i}>{m}</li>
              ))}
            </ol>
          </div>
          {job.results.length ? (
            <ul className="mt-3 text-caption">
              {job.results.map((r) => (
                <li key={r.dataset + r.message} className={r.status === "success" ? "text-text" : "text-critical"}>
                  {r.dataset}: {r.status === "success" ? `${r.loaded.toLocaleString()} rows` : r.message}
                </li>
              ))}
            </ul>
          ) : null}
          {job.status !== "running" ? (
            <Button className="mt-4" onClick={() => setJob(null)}>
              <RefreshCw aria-hidden /> Refresh again
            </Button>
          ) : null}
        </div>
      )}
      {error ? <p role="alert" className="mt-3 text-sm text-critical">{error}</p> : null}
    </Modal>
  );
}

/* ------------------------------------------------------------------ Top bar */

export function TopBar() {
  const { geo, setGeo } = useGeo();
  const pathname = usePathname();
  const [searchOpen, setSearchOpen] = useState(false);
  const [refreshOpen, setRefreshOpen] = useState(false);
  // The mobile menu belongs to the page it was opened on, so navigating closes it without an effect.
  const [menuPath, setMenuPath] = useState<string | null>(null);
  const menuOpen = menuPath === pathname;
  const setMenuOpen = (open: boolean) => setMenuPath(open ? pathname : null);
  const sources = useApi<SourceRecord[]>("sources", (s) => apiGet("/api/sources", undefined, s));

  const readOnly = useReadOnly();
  const updates = useApi<SourceUpdates>(readOnly === false ? "source-updates" : null, (s) => apiGet("/api/sources/updates", undefined, s));
  const newer = (sources.data?.data ?? []).filter((s) => updates.data?.data.newer.includes(s.key));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // The oldest download, so one fresh trial search can't make year-old CDC data look current.
  const oldest = (sources.data?.data ?? []).map((s) => s.last_success_at).filter((v): v is string => !!v).sort()[0] ?? null;
  const failed = (sources.data?.data ?? []).filter((s) => s.status === "failed").length;

  return (
    <header className="sticky top-0 z-30 border-b border-rule bg-page">
      <div className="flex h-16 items-center gap-3 px-4 sm:px-6 lg:px-8">
        <Button variant="ghost" size="sm" className="lg:hidden" aria-label="Open navigation" onClick={() => setMenuOpen(true)}>
          <Menu aria-hidden />
        </Button>
        <span className="lg:hidden">
          <Wordmark compact />
        </span>
        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          className="flex size-9 shrink-0 items-center justify-center gap-2 border-2 border-rule bg-page text-left text-sm hover:bg-pink-soft sm:h-9 sm:w-auto sm:min-w-0 sm:max-w-md sm:flex-1 sm:justify-start sm:px-3"
          aria-label="Find a state or measure"
        >
          <Search className="size-4 shrink-0" aria-hidden />
          {/* Icon-only on phones, where the geography picker needs the room. */}
          <span className="hidden truncate sm:inline">Find a state or measure</span>
          <kbd className="ml-auto hidden border border-rule px-1.5 text-[11px] sm:inline">Ctrl K</kbd>
        </button>
        <div className="ml-auto flex min-w-0 items-center gap-3">
          <Select label="State" hideLabel value={geo} onChange={setGeo} options={GEO_OPTIONS} className="w-40 sm:w-56" />
          <div className="hidden items-center gap-2 xl:flex">
            <span className="text-caption leading-tight text-text-muted">
              Downloaded
              <br />
              <span className="tabular font-bold text-text">{fmtDate(oldest)}</span>
              {failed ? <span className="ml-1 text-critical">· {failed} failed</span> : null}
            </span>
          </div>
          {readOnly === false ? (
            <Button size="sm" variant={newer.length ? "primary" : "outline"} onClick={() => setRefreshOpen(true)} aria-label={newer.length ? "New data available, refresh" : "Refresh data"}>
              <RefreshCw aria-hidden />
              <span className="hidden sm:inline">{newer.length ? "New data" : "Refresh"}</span>
            </Button>
          ) : null}
        </div>
      </div>
      <CommandSearch open={searchOpen} onOpenChange={setSearchOpen} />
      <RefreshDialog
        open={refreshOpen}
        onOpenChange={setRefreshOpen}
        onDone={clearApiCache}
        newer={newer}
      />
      <Sheet open={menuOpen} onOpenChange={setMenuOpen} title="Menu" width="max-w-xs">
        <div className="on-pink -mx-6 -my-6 min-h-full bg-pink">
          <NavLinks onNavigate={() => setMenuOpen(false)} />
        </div>
      </Sheet>
    </header>
  );
}
