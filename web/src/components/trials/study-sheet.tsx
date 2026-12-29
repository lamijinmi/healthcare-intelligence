"use client";

import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";

import { TrialStatus } from "@/components/data/record";
import { Sheet } from "@/components/ui/controls";
import { fmtDate, fmtNum } from "@/lib/format";
import { geoName } from "@/lib/geo";
import { countBy, SPONSOR_CLASS, splitList, STUDY_TYPE, studyUrl } from "@/lib/trials";
import type { Study, StudyLocation } from "@/lib/types";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-sm font-black">{label}</dt>
      <dd className="mt-0.5 text-sm text-text">{children}</dd>
    </div>
  );
}

/** One registry record in full, plus where it has sites. Links out to the authoritative record. */
export function StudySheet({ study, locations, focusState, onClose }: { study: Study | null; locations: StudyLocation[]; focusState: string | null; onClose: () => void }) {
  const s = study;
  const url = s ? studyUrl(s.nct_id) : null;
  const sites = s ? locations.filter((l) => l.nct_id === s.nct_id && l.country === "United States") : [];
  const focusSites = focusState ? sites.filter((l) => l.state_abbr === focusState) : [];
  const siteStates = countBy(sites, (l) => l.state_abbr);
  const types = splitList(s?.intervention_types);

  return (
    <Sheet open={!!s} onOpenChange={(open) => !open && onClose()} title={s?.brief_title ?? ""} description={s ? s.nct_id : undefined} width="max-w-2xl">
      {s ? (
        <div className="flex flex-col gap-6">
          <div className="flex flex-wrap items-center gap-3">
            <TrialStatus status={s.overall_status} label={s.status_label} />
            <span className="text-caption text-text-muted">{STUDY_TYPE[s.study_type ?? ""] ?? s.study_type ?? "Study type not reported"}</span>
            {url ? (
              <a href={url} target="_blank" rel="noopener noreferrer" className="ml-auto inline-flex items-center gap-1.5 text-sm font-bold underline underline-offset-2 hover:text-accent">
                Full record on ClinicalTrials.gov <ExternalLink className="size-3.5" aria-hidden />
                <span className="sr-only">(opens in a new tab)</span>
              </a>
            ) : null}
          </div>

          <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
            <Field label="Run by">
              {s.lead_sponsor ?? "—"}
              {s.sponsor_class ? <span className="block text-caption text-text-muted">{SPONSOR_CLASS[s.sponsor_class] ?? s.sponsor_class}</span> : null}
            </Field>
            <Field label="Enrollment">
              {fmtNum(s.enrollment)}
              {s.enrollment_type ? <span className="block text-caption text-text-muted">{s.enrollment_type === "ACTUAL" ? "Final count" : "Planned"}</span> : null}
            </Field>
            <Field label="Sites">
              {fmtNum(s.n_locations)} total
              <span className="block text-caption text-text-muted">{fmtNum(s.n_us_locations)} in the U.S.</span>
            </Field>
            <Field label="Start">{fmtDate(s.start_date)}</Field>
            <Field label="Main results due">{fmtDate(s.primary_completion_date)}</Field>
            <Field label="Entry updated">{fmtDate(s.last_updated)}</Field>
          </dl>

          <div className="grid gap-6 sm:grid-cols-2">
            <section>
              <h3 className="mb-2 border-t border-ink pt-2">Conditions</h3>
              <ul className="flex flex-col gap-1 text-sm text-text">
                {splitList(s.conditions).map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </section>
            <section>
              <h3 className="mb-2 border-t border-ink pt-2">Treatments</h3>
              <ul className="flex flex-col gap-1 text-sm text-text">
                {splitList(s.interventions).map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
              {types.length ? <p className="mt-2 text-caption text-text-muted">Types: {types.map((t) => t.toLowerCase().replace(/_/g, " ")).join(", ")}</p> : null}
            </section>
          </div>

          <section>
            <h3 className="mb-2 border-t border-ink pt-2">{focusState ? `Sites in ${geoName(focusState)}` : "U.S. sites by state"}</h3>
            {focusState ? (
              focusSites.length ? (
                <ul className="divide-y divide-rule border-y border-rule text-sm">
                  {focusSites.map((l, i) => (
                    <li key={`${l.facility}-${i}`} className="flex justify-between gap-4 py-2">
                      <span className="text-text">{l.facility ?? "Facility not named"}</span>
                      <span className="shrink-0 text-text-muted">{l.city}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-text-muted">No sites listed in {geoName(focusState)}.</p>
              )
            ) : null}
            {siteStates.length ? (
              <p className="mt-3 text-caption text-text-muted">
                By state: {siteStates.slice(0, 12).map(([st, n]) => `${st} ${n}`).join(", ")}
                {siteStates.length > 12 ? `, and ${siteStates.length - 12} more states` : ""}
              </p>
            ) : null}
          </section>

          <p className="border-t-[6px] border-ink pt-2 text-caption">
            The study’s sponsor writes this entry, and it can be out of date. Whether you can join is up to the study team, so ask them or your doctor.
          </p>
        </div>
      ) : null}
    </Sheet>
  );
}
