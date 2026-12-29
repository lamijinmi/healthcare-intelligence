/** Typed client for the local FastAPI service (proxied at /api by Next.js). */

export interface SourceCitation {
  key: string;
  source: string;
  title: string;
  dataset_id: string;
  period: string;
  landing_page: string;
  dictionary_url: string;
  source_updated_at: string | null;
  retrieved_at: string | null;
}

export interface Envelope<T> {
  data: T;
  meta: Record<string, unknown> & { sources?: SourceCitation[] };
}

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code = "http_error") {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
  }

  /** Short, actionable explanation for the interface. */
  get guidance(): string {
    if (this.status === 0) return "The data service didn’t answer. It may be busy, so give it a minute and try again. If you run this app yourself, check that scripts/run_api.py is running (step 2 in the README).";
    if (this.status === 502) return "CDC, CMS or ClinicalTrials.gov didn’t respond. You still have your last download.";
    if (this.status === 503) return this.message;
    if (this.status >= 500) return "The data service hit an unexpected error. If you run this app yourself, the details are in logs/app.log.";
    return this.message;
  }
}

async function parse<T>(response: Response): Promise<Envelope<T>> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // non-JSON (proxy error page): handled below
  }
  if (!response.ok) {
    const err = (body as { error?: { message?: string; code?: string } } | null)?.error;
    // The API always answers errors as JSON. A bare 5xx is the Next.js proxy failing to reach it.
    if (!err && response.status >= 500) throw new ApiRequestError("Could not reach the data service", 0, "network");
    throw new ApiRequestError(err?.message ?? `Request failed (${response.status})`, response.status, err?.code);
  }
  return body as Envelope<T>;
}

export async function apiGet<T>(path: string, params?: Record<string, string | number | undefined | null>, signal?: AbortSignal) {
  const query = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== null && v !== "") query.set(k, String(v));
  }
  const url = query.size ? `${path}?${query}` : path;
  let response: Response;
  try {
    response = await fetch(url, { signal, headers: { Accept: "application/json" } });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiRequestError("Network error", 0, "network");
  }
  return parse<T>(response);
}

export async function apiPost<T>(path: string, body: unknown, signal?: AbortSignal) {
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiRequestError("Network error", 0, "network");
  }
  return parse<T>(response);
}

export interface ExportRequest {
  filename: string;
  columns: { key: string; label: string }[];
  rows: Record<string, unknown>[];
  dataset_keys: string[];
  notes?: string[];
}

/** Ask the API to build a CSV/XLSX (formula-safe, with provenance sheet) and save it. */
export async function downloadExport(format: "csv" | "xlsx", request: ExportRequest): Promise<void> {
  const response = await fetch(`/api/export/${format}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes: [], ...request }),
  });
  if (!response.ok) {
    await parse(response);
    return;
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${request.filename}.${format}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
