"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { ApiRequestError, type Envelope } from "@/lib/api";

const cache = new Map<string, Envelope<unknown>>();

interface Shared {
  promise: Promise<Envelope<unknown>>;
  controller: AbortController;
  users: number;
}
const inFlight = new Map<string, Shared>();

/** Components that want the same key share one request, which is cancelled once none of them does. */
function shareRequest(key: string, fetcher: (signal: AbortSignal) => Promise<Envelope<unknown>>) {
  const controller = new AbortController();
  const shared: Shared = inFlight.get(key) ?? { controller, promise: fetcher(controller.signal), users: 0 };
  inFlight.set(key, shared);
  shared.users += 1;
  const forget = () => inFlight.get(key) === shared && inFlight.delete(key);
  return {
    promise: shared.promise.finally(forget),
    release: () => {
      shared.users -= 1;
      if (shared.users > 0) return;
      shared.controller.abort();
      forget();
    },
  };
}

/** Bumped whenever cached data is dropped, so every mounted hook that needs it refetches. */
let generation = 0;
const listeners = new Set<() => void>();
const bump = () => {
  generation += 1;
  listeners.forEach((listener) => listener());
};
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export interface ApiState<T> {
  data: Envelope<T> | undefined;
  error: ApiRequestError | undefined;
  /** True until this key has data or an error. */
  loading: boolean;
  /** True while newer data for the same key replaces what is on screen. */
  refreshing: boolean;
  reload: () => void;
}

/** The last request that finished, successfully or not. */
interface Settled<T> {
  key: string;
  attempt: number;
  data?: Envelope<T>;
  error?: ApiRequestError;
}

/**
 * Fetch with an in-memory cache. Data is only ever returned for the key that was asked for, so one
 * place's numbers can never appear under another place's name while a request is in flight.
 */
export function useApi<T>(key: string | null, fetcher: (signal: AbortSignal) => Promise<Envelope<T>>): ApiState<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const attempt = useSyncExternalStore(subscribe, () => generation, () => 0);
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  const cached = key ? (cache.get(key) as Envelope<T> | undefined) : undefined;
  const mine = settled && settled.key === key ? settled : null;
  const current = mine?.attempt === attempt;

  useEffect(() => {
    if (!key || cache.has(key)) return;
    const { promise, release } = shareRequest(key, fetcherRef.current);
    let released = false;
    promise
      .then((result) => {
        if (released) return;
        cache.set(key, result);
        setSettled({ key, attempt, data: result as Envelope<T> });
      })
      .catch((err: unknown) => {
        if (released) return;
        setSettled({ key, attempt, error: err instanceof ApiRequestError ? err : new ApiRequestError(String(err), 0, "unknown") });
      });
    return () => {
      released = true;
      release();
    };
  }, [key, attempt]);

  const reload = useCallback(() => {
    if (key) invalidateApi(key);
  }, [key]);

  const data = cached ?? mine?.data;
  const error = current && !data ? mine?.error : undefined;
  return { data, error, loading: !!key && !data && !error, refreshing: !!key && !!data && !cached && !current, reload };
}

/** Drop one cached response (a retry, or a trial search that was just run again). */
export function invalidateApi(key: string): void {
  cache.delete(key);
  inFlight.delete(key);
  bump();
}

export function clearApiCache(): void {
  cache.clear();
  inFlight.clear();
  bump();
}
