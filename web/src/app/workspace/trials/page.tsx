"use client";

import { EmptyState, ErrorState, LoadingBlock, PageHeader, Section } from "@/components/data/panel";
import { useReadOnly } from "@/components/shell/needs-data";
import { TrialResultsView } from "@/components/trials/results";
import { TrialSearchForm, type TrialOptions } from "@/components/trials/search-form";
import { apiGet } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDate, fmtNum } from "@/lib/format";
import { geoName } from "@/lib/geo";
import { useGeo } from "@/lib/geo-context";
import type { TrialSearchRecord } from "@/lib/types";
import { describeSearch } from "@/lib/trials";
import { invalidateApi, useApi } from "@/lib/use-api";
import { useQueryParam } from "@/lib/use-query-param";

const SEARCH_KEY_RE = /^[0-9a-f]{16}$/;

export default function TrialsPage() {
  const { geo, isNational } = useGeo();
  const readOnly = useReadOnly();
  const [keyParam, setKeyParam] = useQueryParam("search", "");
  const searches = useApi<TrialSearchRecord[]>("trial-searches", (s) => apiGet("/api/trials/searches", undefined, s));
  const options = useApi<TrialOptions>("trial-options", (s) => apiGet("/api/trials/options", undefined, s));

  const list = searches.data?.data ?? [];
  const stateName = isNational ? null : geoName(geo);
  // Default to the latest cached search for the focus state, then the latest overall.
  const fallback = list.find((s) => stateName && s.description.includes(`state=${stateName}`)) ?? list[0];
  // A search that just ran is not in the list until the list reloads.
  const known = searches.loading || searches.refreshing || list.some((s) => s.search_key === keyParam);
  const activeKey = SEARCH_KEY_RE.test(keyParam) && known ? keyParam : (fallback?.search_key ?? "");

  return (
    <>
      <PageHeader
        title="Clinical trials"
        lede="Studies from ClinicalTrials.gov, by condition, treatment and place."
      />

      <div className="mt-8">
        {readOnly ? (
          <p className="max-w-prose">This copy is read-only, so you can open the saved searches below but not run new ones.</p>
        ) : (
          <TrialSearchForm
            key={geo}
            defaultState={isNational ? "" : geo}
            options={options.data?.data}
            onSearched={(outcome) => {
              // The same search has the same key, so drop the copy on screen as well.
              invalidateApi(`trials:${outcome.search_key}`);
              searches.reload();
              setKeyParam(outcome.search_key);
            }}
          />
        )}
      </div>

      <Section title="Saved searches" description={readOnly ? undefined : "Saved on this computer. Running one again within 24 hours reuses the saved copy."}>
        {searches.error ? (
          <ErrorState error={searches.error} onRetry={searches.reload} />
        ) : searches.loading ? (
          <LoadingBlock rows={3} />
        ) : list.length ? (
          <ul className="border-b border-rule">
            {list.map((s) => {
              const active = s.search_key === activeKey;
              const label = describeSearch(s.params);
              const capped = s.total_count != null && s.total_count > s.fetched_count;
              return (
                <li key={s.search_key} className="border-t border-rule">
                  <button
                    type="button"
                    aria-current={active ? "true" : undefined}
                    onClick={() => setKeyParam(s.search_key)}
                    className={cn("flex w-full flex-wrap items-baseline justify-between gap-x-6 px-2 py-2 text-left", active ? "bg-ink text-on-ink" : "hover:bg-pink-soft")}
                  >
                    <span>
                      <b className="font-black">{label.title}</b> <span className="text-sm">{label.scope}</span>
                    </span>
                    <span className="tabular text-sm">
                      {fmtNum(s.fetched_count)}
                      {capped ? ` of ${fmtNum(s.total_count)}` : ""} studies, {fmtDate(s.retrieved_at)}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        ) : (
          <EmptyState title="No searches yet">Enter a condition above, such as asthma.</EmptyState>
        )}
      </Section>

      {activeKey ? <TrialResultsView key={activeKey} searchKey={activeKey} focusState={isNational ? null : geo} /> : null}
    </>
  );
}
