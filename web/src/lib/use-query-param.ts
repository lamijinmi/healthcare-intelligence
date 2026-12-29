"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

/**
 * One URL query parameter as state, so views can be linked and survive reloads.
 * Values outside `allowed` (when given) fall back to `fallback`; setting the fallback removes the param.
 */
export function useQueryParam(name: string, fallback: string, allowed?: readonly string[]): [string, (value: string) => void] {
  const params = useSearchParams();
  const router = useRouter();
  const raw = params.get(name);
  const value = raw && (!allowed || allowed.includes(raw)) ? raw : fallback;

  const setValue = useCallback(
    (next: string) => {
      // Read the URL now, not at render: a slow request may call this after other parameters changed.
      const q = new URLSearchParams(window.location.search);
      if (next === fallback) q.delete(name);
      else q.set(name, next);
      const query = q.toString();
      router.replace(query ? `${window.location.pathname}?${query}` : window.location.pathname, { scroll: false });
    },
    [router, name, fallback],
  );

  return [value, setValue];
}
