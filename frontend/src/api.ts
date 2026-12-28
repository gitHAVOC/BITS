// Small typed client for the framework API. Keys are held by the caller (React state,
// memory only) and passed per request; nothing is written to storage.
import type {
  Approval, AuditEvent, Breakdown, Change, ChangePage, Config, CreatedChange, Factors, Gate,
  Job, JobRequest, PipelineRun, TargetStatus, ValidationRow, Whoami,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, public detail: string) {
    super(`HTTP ${status}: ${detail}`);
  }
}

type Fetch = typeof fetch;

function detailOf(body: unknown, fallback: string): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : String(d)))
        .join("; ");
    }
  }
  return fallback;
}

export class Api {
  constructor(
    private key: () => string | undefined,
    private fetcher: Fetch = fetch.bind(globalThis),
    /** Backend origin, e.g. "http://127.0.0.1:8000"; "" means the page's own origin. */
    readonly base: string = "",
  ) {
    this.base = base.replace(/\/+$/, "");
  }

  /** A client that sends a different key (e.g. the approver's) for a few calls. */
  withKey(key: string | undefined): Api {
    return new Api(() => key, this.fetcher, this.base);
  }

  url(path: string): string {
    return `${this.base}${path}`;
  }

  async request<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = { Accept: "application/json" };
    const key = this.key();
    if (key) headers["X-API-Key"] = key;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    let res: Response;
    try {
      res = await this.fetcher(this.url(path), {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (err) {
      // Network failure, CORS refusal or a blocked private-network request.
      throw new ApiError(0, `cannot reach the backend at ${this.base || "this site"} (${
        err instanceof Error ? err.message : String(err)})`);
    }
    const text = await res.text();
    let parsed: unknown = null;
    try {
      parsed = text ? JSON.parse(text) : null;
    } catch {
      parsed = text;
    }
    if (!res.ok) throw new ApiError(res.status, detailOf(parsed, res.statusText || text));
    return parsed as T;
  }

  get = <T>(path: string) => this.request<T>("GET", path);
  post = <T>(path: string, body?: unknown) => this.request<T>("POST", path, body ?? {});

  config = () => this.get<Config>("/api/config");
  health = () => this.get<{ status: string }>("/api/health");
  whoami = () => this.get<Whoami>("/api/whoami");
  preview = (f: Factors & { change_type?: string; change_id?: number }) =>
    this.get<Breakdown>(`/api/risk/preview?${new URLSearchParams(Object.entries(f).map(([k, v]) => [k, String(v)]))}`);
  changes = (params: Record<string, string | number>) =>
    this.get<ChangePage>(`/api/changes?${new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]))}`);
  change = (id: number) => this.get<Change>(`/api/changes/${id}`);
  createChange = (body: Factors & { title: string; description: string; change_type?: string; environment?: string; component?: string }) =>
    this.post<CreatedChange>("/api/changes", body);
  reassess = (id: number, body: Partial<Factors>) =>
    this.post<CreatedChange & { previous_risk_level: string; invalidated_checks: string[] }>(
      `/api/changes/${id}/reassess`, body);
  breakdown = (id: number) => this.get<Breakdown>(`/api/changes/${id}/breakdown`);
  gate = (id: number) => this.get<Gate>(`/api/changes/${id}/gate`);
  validations = (id: number) => this.get<ValidationRow[]>(`/api/changes/${id}/validation-runs`);
  recordValidation = (id: number, body: Record<string, unknown>) =>
    this.post<{ recorded: boolean; status: string }>(`/api/changes/${id}/validation-runs`, body);
  approvals = (id: number) => this.get<Approval[]>(`/api/changes/${id}/approvals`);
  approve = (id: number, body: { decision: string; justification?: string; approver?: string; on_behalf_of?: string }) =>
    this.post<Approval>(`/api/changes/${id}/approvals`, body);
  override = (id: number, reason: string, actor?: string) =>
    this.post<{ overridden: boolean; gate: Gate }>(`/api/changes/${id}/gate-overrides`, { reason, actor });
  pipelines = (id: number) => this.get<PipelineRun[]>(`/api/changes/${id}/pipeline-runs`);
  recordPipeline = (id: number, body: Record<string, unknown>) =>
    this.post<{ pipeline_run_id: number }>(`/api/changes/${id}/pipeline-runs`, body);
  audit = (id: number) => this.get<AuditEvent[]>(`/api/changes/${id}/audit`);
  target = () => this.get<TargetStatus>("/api/target");
  jobs = (changeId?: number) => this.get<Job[]>(changeId ? `/api/jobs?change_id=${changeId}` : "/api/jobs");
  job = (id: number) => this.get<Job>(`/api/jobs/${id}`);
  submitJob = (body: JobRequest) => this.post<Job>("/api/jobs", body);
  summary = () => this.get<Record<string, unknown>>("/api/reports/summary");

  /** Submit a job and poll until it finishes; ``onUpdate`` sees the streamed output. */
  async runJob(body: JobRequest, onUpdate?: (job: Job) => void, intervalMs = 600, timeoutMs = 600_000): Promise<Job> {
    let job = await this.submitJob(body);
    onUpdate?.(job);
    const deadline = Date.now() + timeoutMs;
    while (job.status === "queued" || job.status === "running") {
      if (Date.now() > deadline) throw new Error(`job ${job.id} did not finish in time`);
      await new Promise((r) => setTimeout(r, intervalMs));
      job = await this.job(job.id);
      onUpdate?.(job);
    }
    return job;
  }
}

export function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 0) return err.detail;
    return err.detail ? `${err.status}: ${err.detail}` : `HTTP ${err.status}`;
  }
  return err instanceof Error ? err.message : String(err);
}
