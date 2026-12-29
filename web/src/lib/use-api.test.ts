import { act, renderHook, waitFor } from "@testing-library/react";

import { ApiRequestError, type Envelope } from "./api";
import { clearApiCache, invalidateApi, useApi } from "./use-api";

const envelope = <T,>(data: T): Envelope<T> => ({ data, meta: {} });

afterEach(() => clearApiCache());

describe("useApi", () => {
  it("reports loading on the very first render, before any request settles", async () => {
    const fetcher = vi.fn().mockResolvedValue(envelope([1, 2]));
    const { result } = renderHook(() => useApi("k1", fetcher));
    expect(result.current.loading).toBe(true);
    expect(result.current.data).toBeUndefined();
    await waitFor(() => expect(result.current.data?.data).toEqual([1, 2]));
    expect(result.current.loading).toBe(false);
  });

  it("serves a cached key without refetching", async () => {
    const fetcher = vi.fn().mockResolvedValue(envelope("x"));
    const first = renderHook(() => useApi("shared", fetcher));
    await waitFor(() => expect(first.result.current.data).toBeDefined());
    const calls = fetcher.mock.calls.length;
    const second = renderHook(() => useApi("shared", fetcher));
    expect(second.result.current.data?.data).toBe("x");
    expect(second.result.current.loading).toBe(false);
    expect(fetcher.mock.calls.length).toBe(calls);
  });

  it("sends one request when several components want the same key, and cancels it only when none still do", async () => {
    let resolve: (v: Envelope<string>) => void = () => {};
    const signals: AbortSignal[] = [];
    const fetcher = vi.fn((signal: AbortSignal) => {
      signals.push(signal);
      return new Promise<Envelope<string>>((r) => (resolve = r));
    });
    const first = renderHook(() => useApi("both", fetcher));
    const second = renderHook(() => useApi("both", fetcher));
    expect(fetcher).toHaveBeenCalledTimes(1);
    first.unmount();
    expect(signals[0]!.aborted).toBe(false);
    await act(async () => resolve(envelope("x")));
    expect(second.result.current.data?.data).toBe("x");

    const third = renderHook(() => useApi("alone", fetcher));
    third.unmount();
    expect(signals[1]!.aborted).toBe(true);
  });

  it("asks again after a refresh instead of reusing a request that began before it", async () => {
    const resolvers: ((v: Envelope<string>) => void)[] = [];
    const fetcher = vi.fn(() => new Promise<Envelope<string>>((r) => void resolvers.push(r)));
    const hooks = [renderHook(() => useApi("race", fetcher)), renderHook(() => useApi("race", fetcher))];
    act(() => clearApiCache());
    expect(fetcher).toHaveBeenCalledTimes(2);
    await act(async () => resolvers[0]!(envelope("before")));
    await act(async () => resolvers[1]!(envelope("after")));
    hooks.forEach((h) => expect(h.result.current.data?.data).toBe("after"));
  });

  it("never shows one key's data under another key", async () => {
    let resolveB: (v: Envelope<string>) => void = () => {};
    const fetchA = vi.fn(() => Promise.resolve(envelope("A")));
    const fetchB = vi.fn(() => new Promise<Envelope<string>>((r) => (resolveB = r)));
    const { result, rerender } = renderHook(({ k, f }) => useApi(k, f), { initialProps: { k: "A", f: fetchA } });
    await waitFor(() => expect(result.current.data?.data).toBe("A"));
    rerender({ k: "B", f: fetchB });
    expect(result.current.data).toBeUndefined();
    expect(result.current.loading).toBe(true);
    await act(async () => resolveB(envelope("B")));
    await waitFor(() => expect(result.current.data?.data).toBe("B"));
  });

  it("refetches mounted hooks after a data refresh, keeping the old copy until the new one arrives", async () => {
    let resolveNew: (v: Envelope<string>) => void = () => {};
    const fetcher = vi.fn(() => new Promise<Envelope<string>>((r) => (resolveNew = r)));
    fetcher.mockImplementationOnce(() => Promise.resolve(envelope("old")));
    const { result } = renderHook(() => useApi("refresh", fetcher));
    await waitFor(() => expect(result.current.data?.data).toBe("old"));
    act(() => clearApiCache());
    expect(result.current.data?.data).toBe("old");
    expect(result.current.refreshing).toBe(true);
    await act(async () => resolveNew(envelope("new")));
    expect(result.current.data?.data).toBe("new");
    expect(result.current.refreshing).toBe(false);
  });

  it("refetches one key after it is invalidated (a trial search run again)", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(envelope("old")).mockResolvedValue(envelope("new"));
    const { result } = renderHook(() => useApi("trials:1", fetcher));
    await waitFor(() => expect(result.current.data?.data).toBe("old"));
    act(() => invalidateApi("trials:1"));
    await waitFor(() => expect(result.current.data?.data).toBe("new"));
  });

  it("does not carry data across a null key (closed detail views)", async () => {
    const fetcher = vi.fn(() => new Promise<Envelope<string>>(() => {}));
    fetcher.mockImplementationOnce(() => Promise.resolve(envelope("hospital A")));
    fetcher.mockImplementationOnce(() => Promise.resolve(envelope("hospital A")));
    const { result, rerender } = renderHook(({ k }: { k: string | null }) => useApi(k, fetcher), { initialProps: { k: "A" as string | null } });
    await waitFor(() => expect(result.current.data?.data).toBe("hospital A"));
    rerender({ k: null });
    rerender({ k: "B" });
    expect(result.current.data).toBeUndefined();
    expect(result.current.loading).toBe(true);
  });

  it("surfaces errors and clears them on reload", async () => {
    const fetcher = vi.fn().mockRejectedValue(new ApiRequestError("down", 502));
    const { result } = renderHook(() => useApi("err", fetcher));
    await waitFor(() => expect(result.current.error?.status).toBe(502));
    expect(result.current.loading).toBe(false);
    fetcher.mockResolvedValue(envelope("ok"));
    act(() => result.current.reload());
    expect(result.current.error).toBeUndefined();
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.data?.data).toBe("ok"));
  });

  it("does nothing without a key", () => {
    const fetcher = vi.fn();
    const { result } = renderHook(() => useApi(null, fetcher));
    expect(result.current.loading).toBe(false);
    expect(fetcher).not.toHaveBeenCalled();
  });
});
