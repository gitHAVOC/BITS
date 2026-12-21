import { Api, ApiError, errorText } from "../api";
import { fakeFetch } from "./fakeServer";

describe("Api client", () => {
  it("sends the active key and parses JSON", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const api = new Api(() => "bits_k_secret", fakeFetch({ "GET /api/whoami": () => ({ body: { name: "a", role: "admin" } }) }, calls));
    expect((await api.whoami()).role).toBe("admin");
    expect((calls[0].init.headers as Record<string, string>)["X-API-Key"]).toBe("bits_k_secret");
  });

  it("sends no key header when none is set", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    await new Api(() => undefined, fakeFetch({ "GET /api/health": () => ({ body: { status: "UP" } }) }, calls)).health();
    expect(calls[0].init.headers).not.toHaveProperty("X-API-Key");
  });

  it("withKey switches the key for one client only", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const base = new Api(() => "submitter", fakeFetch({ "GET /api/health": () => ({ body: {} }) }, calls));
    await base.withKey("approver").health();
    await base.health();
    expect(calls.map((c) => (c.init.headers as Record<string, string>)["X-API-Key"])).toEqual(["approver", "submitter"]);
  });

  it("turns FastAPI errors (string and 422 list) into readable messages", async () => {
    const api = new Api(() => undefined, fakeFetch({
      "GET /api/changes/9": () => ({ status: 404, body: { detail: "Change not found" } }),
      "POST /api/changes": () => ({ status: 422, body: { detail: [{ msg: "title too short" }, { msg: "impact > 100" }] } }),
    }));
    await expect(api.change(9)).rejects.toThrow(ApiError);
    await api.change(9).catch((e) => expect(errorText(e)).toBe("404: Change not found"));
    await api.createChange({ title: "x", description: "y", impact: 1, complexity: 1, criticality: 1, history: 1 })
      .catch((e) => expect(errorText(e)).toBe("422: title too short; impact > 100"));
  });

  it("runJob polls until the job finishes and reports every update", async () => {
    let polls = 0;
    const api = new Api(() => undefined, fakeFetch({
      "POST /api/jobs": () => ({ status: 202, body: { id: 3, status: "queued", output: "" } }),
      "GET /api/jobs/3": () => {
        polls += 1;
        return { body: polls < 3 ? { id: 3, status: "running", output: `line ${polls}` }
                                 : { id: 3, status: "succeeded", exit_code: 0, output: "done" } };
      },
    }));
    const seen: string[] = [];
    const job = await api.runJob({ kind: "rollback" }, (j) => seen.push(j.status), 1);
    expect(job.exit_code).toBe(0);
    expect(seen).toEqual(["queued", "running", "running", "succeeded"]);
  });

  it("prefixes a configured backend URL and explains network failures", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const seen: string[] = [];
    const recording = (async (input: RequestInfo | URL, init?: RequestInit) => {
      seen.push(String(input));
      return fakeFetch({ "GET /api/health": () => ({ body: {} }) }, calls)(input, init);
    }) as typeof fetch;
    await new Api(() => undefined, recording, "http://127.0.0.1:8000/").health();
    expect(seen).toEqual(["http://127.0.0.1:8000/api/health"]);
    const offline = (async () => { throw new TypeError("Failed to fetch"); }) as typeof fetch;
    await new Api(() => undefined, offline, "http://127.0.0.1:8000").health().catch((e) =>
      expect(errorText(e)).toBe("cannot reach the backend at http://127.0.0.1:8000 (Failed to fetch)"));
  });
});
