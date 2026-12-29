"use client";

import { LoaderCircle, Search } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Chips, Select, TextField } from "@/components/ui/controls";
import { apiPost, ApiRequestError } from "@/lib/api";
import { STATES } from "@/lib/geo";
import type { TrialSearchOutcome } from "@/lib/types";

const ANYWHERE = "ANY";
const RECORD_CAPS = ["100", "250", "500", "1000", "2000"];

export interface TrialOptions {
  statuses: Record<string, string>;
  phases: Record<string, string>;
}

/** Runs a registry search through the API (which caches it for 24 hours) and reports the new search key. */
export function TrialSearchForm({ defaultState, options, onSearched }: { defaultState: string; options: TrialOptions | undefined; onSearched: (outcome: TrialSearchOutcome) => void }) {
  const [condition, setCondition] = useState("");
  const [intervention, setIntervention] = useState("");
  const [state, setState] = useState(defaultState || ANYWHERE);
  const [statuses, setStatuses] = useState<string[]>([]);
  const [phases, setPhases] = useState<string[]>([]);
  const [cap, setCap] = useState("500");
  const [force, setForce] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<{ tone: "error" | "info"; text: string } | null>(null);

  // Leaving the page cancels the search, so a slow answer can't change the URL of the next screen.
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!condition.trim() && !intervention.trim()) {
      setMessage({ tone: "error", text: "Enter a condition or a treatment first." });
      return;
    }
    setPending(true);
    setMessage({ tone: "info", text: "A large search can take up to a minute." });
    const controller = new AbortController();
    request.current = controller;
    try {
      const result = await apiPost<TrialSearchOutcome>("/api/trials/search", {
        condition: condition.trim(),
        intervention: intervention.trim(),
        state: state === ANYWHERE ? "" : state,
        statuses,
        phases,
        max_records: Number(cap),
        force,
      }, controller.signal);
      const o = result.data;
      setMessage({
        tone: "info",
        text: `Showing ${o.fetched.toLocaleString()} of ${(o.total_count ?? o.fetched).toLocaleString()} matching studies${o.from_cache ? ", from the copy saved in the last 24 hours" : ""}.`,
      });
      onSearched(o);
    } catch (error) {
      if (controller.signal.aborted) return;
      setMessage({ tone: "error", text: error instanceof ApiRequestError ? error.guidance : "The search didn’t finish. Try it again." });
    } finally {
      setPending(false);
    }
  };

  const toOptions = (record: Record<string, string> | undefined) => Object.entries(record ?? {}).map(([value, label]) => ({ value, label }));

  return (
    <form onSubmit={submit} className="mt-8" aria-describedby="trial-search-status">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-[2fr_2fr_1.3fr_0.8fr]">
        <TextField label="Condition" name="condition" value={condition} onChange={setCondition} placeholder="type 2 diabetes" icon={<Search className="size-4 text-text-muted" aria-hidden />} />
        <TextField label="Treatment (optional)" name="intervention" value={intervention} onChange={setIntervention} placeholder="semaglutide, exercise" />
        <Select
          label="Where"
          value={state}
          onChange={setState}
          options={[{ value: ANYWHERE, label: "Anywhere in the U.S." }, ...STATES.map((s) => ({ value: s.abbr, label: `${s.name} (${s.abbr})` }))]}
        />
        <Select label="Most to fetch" value={cap} onChange={setCap} options={RECORD_CAPS.map((c) => ({ value: c, label: Number(c).toLocaleString() }))} />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Chips label="Status (leave blank for any)" value={statuses} onChange={setStatuses} options={toOptions(options?.statuses)} />
        <Chips label="Phase (leave blank for any)" value={phases} onChange={setPhases} options={toOptions(options?.phases)} />
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3">
        <Button type="submit" variant="primary" disabled={pending}>
          {pending ? <LoaderCircle className="animate-spin" aria-hidden /> : <Search aria-hidden />}
          {pending ? "Searching…" : "Search ClinicalTrials.gov"}
        </Button>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} className="size-4 accent-accent" />
          Skip the saved copy and search again
        </label>
        <p id="trial-search-status" role="status" aria-live="polite" className={message?.tone === "error" ? "text-caption font-bold text-critical" : "text-caption text-text-muted"}>
          {message?.text}
        </p>
      </div>
    </form>
  );
}
