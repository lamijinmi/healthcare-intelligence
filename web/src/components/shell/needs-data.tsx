import type { ReactNode } from "react";

import { EmptyState } from "@/components/data/panel";
import { sourceName } from "@/components/data/record";
import { apiGet } from "@/lib/api";
import type { SourceRecord } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/** Which of these datasets have never been downloaded. */
export function useMissingData(keys: string[]): SourceRecord[] {
  const sources = useApi<SourceRecord[]>("sources", (s) => apiGet("/api/sources", undefined, s));
  return (sources.data?.data ?? []).filter((s) => keys.includes(s.key) && !s.last_success_at);
}

/** Undefined until the server answers, so nothing flashes up only to disappear. */
export function useReadOnly(): boolean | undefined {
  const sources = useApi<SourceRecord[]>("sources", (s) => apiGet("/api/sources", undefined, s));
  return sources.data?.meta.read_only as boolean | undefined;
}

/** Without this, a screen with no download behind it would read as "CDC published nothing". */
export function NeedsData({ keys, children }: { keys: string[]; children: ReactNode }) {
  const missing = useMissingData(keys);
  if (!missing.length) return children;
  return (
    <EmptyState title="The data for this screen hasn’t been downloaded yet">
      Press Refresh at the top of the page. CDC and CMS together take 5 to 8 minutes. Still missing: {missing.map(sourceName).join(", ")}.
    </EmptyState>
  );
}
