import { apiGet, apiPost, ApiRequestError } from "./api";
import { cn } from "./cn";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiGet / apiPost", () => {
  it("drops empty parameters and returns the envelope", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(200, { data: [1], meta: {} }));
    vi.stubGlobal("fetch", fetchMock);
    const result = await apiGet<number[]>("/api/x", { geo: "GA", empty: "", none: null, missing: undefined, n: 3 });
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/x?geo=GA&n=3");
    expect(result.data).toEqual([1]);
  });

  it("raises the server's message from the error envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(400, { data: null, error: { code: "invalid_request", message: "Unknown state code: 'ZZ'" } })));
    await expect(apiPost("/api/x", {})).rejects.toMatchObject({ status: 400, code: "invalid_request", message: "Unknown state code: 'ZZ'" });
  });

  it("maps network failures to an actionable status 0 error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = await apiGet("/api/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiRequestError);
    expect((error as ApiRequestError).guidance).toMatch(/busy.*run_api\.py/);
  });

  it("treats a bare 500 as the proxy failing to reach the API, and a JSON 500 as the API's own error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response("Internal Server Error", { status: 500 })).mockResolvedValueOnce(json(500, { error: { code: "internal_error", message: "boom" } })));
    const proxy = (await apiGet("/api/x").catch((e: unknown) => e)) as ApiRequestError;
    const server = (await apiGet("/api/x").catch((e: unknown) => e)) as ApiRequestError;
    expect(proxy.guidance).toMatch(/run_api\.py/);
    expect(server.guidance).toMatch(/logs\/app\.log/);
  });
});

describe("ApiRequestError.guidance", () => {
  it("explains upstream and server failures without leaking internals", () => {
    expect(new ApiRequestError("boom", 502).guidance).toMatch(/still have your last download/);
    expect(new ApiRequestError("Traceback ...", 500).guidance).not.toMatch(/Traceback/);
    expect(new ApiRequestError("Needs a key", 503).guidance).toBe("Needs a key");
  });
});

describe("cn", () => {
  it("keeps custom font sizes alongside text colours", () => {
    expect(cn("text-caption font-medium text-text-muted")).toBe("text-caption font-medium text-text-muted");
  });

  it("still resolves genuine conflicts", () => {
    expect(cn("text-caption", "text-body")).toBe("text-body");
    expect(cn("px-2", "px-4")).toBe("px-4");
  });
});
