import { Api } from "../api";
import { runScenario, SCENARIOS, type StepState } from "../scenarios";
import { fakeFetch, preview } from "./fakeServer";

function previewRoute(url: URL) {
  const n = (k: string) => Number(url.searchParams.get(k));
  return { body: preview(n("impact"), n("complexity"), n("criticality"), n("history")) };
}

describe("scenarios", () => {
  it("the boundary scenario passes against the integer formula", async () => {
    const api = new Api(() => undefined, fakeFetch({ "GET /api/risk/preview": previewRoute }));
    const states: StepState[] = [];
    const ok = await runScenario(SCENARIOS.find((s) => s.id === "boundary")!,
      { api, approverApi: api, jobsEnabled: false }, (i, s) => { states[i] = s; });
    expect(ok).toBe(true);
    expect(states.map((s) => s.status)).toEqual(["passed", "passed"]);
    expect(states[0].detail).toBe("score 70.00 is HIGH");
  });

  it("detects a float-style misclassification", async () => {
    const api = new Api(() => undefined, fakeFetch({
      "GET /api/risk/preview": () => ({ body: { ...preview(92, 56, 79, 27), risk_level: "MEDIUM" } }),
    }));
    const states: StepState[] = [];
    const ok = await runScenario(SCENARIOS[0], { api, approverApi: api, jobsEnabled: false }, (i, s) => { states[i] = s; });
    expect(ok).toBe(false);
    expect(states[0]).toMatchObject({ status: "failed", detail: "got 70 MEDIUM" });
    expect(states[1].status).toBe("skipped");
  });

  it("job scenarios are skipped when the server has jobs disabled", async () => {
    const api = new Api(() => undefined, fakeFetch({}));
    const scenario = SCENARIOS.find((s) => s.id === "rollback")!;
    const states: StepState[] = [];
    expect(await runScenario(scenario, { api, approverApi: api, jobsEnabled: false }, (i, s) => { states[i] = s; })).toBe(false);
    expect(states.every((s) => s.status === "skipped")).toBe(true);
  });

  it("the rollback scenario expects exit 1 and the previous version afterwards", async () => {
    let deployed = "v4";
    const api = new Api(() => undefined, fakeFetch({
      "POST /api/changes": () => ({ status: 201, body: { change_id: 7, risk_score: 20, risk_level: "LOW", policy: {} } }),
      "POST /api/jobs": (_u, init) => {
        const body = JSON.parse(String(init.body));
        const exit = body.kind === "deploy" && body.fault ? 1 : 0;
        if (body.kind === "deploy" && !body.fault) deployed = body.version;
        return { status: 202, body: { id: 1, status: "succeeded", exit_code: exit, meaning: "m", output: "" } };
      },
      "GET /api/target": () => ({ body: { deployed_version: deployed, version: deployed, status: "UP", reachable: true, history: [] } }),
    }));
    const states: StepState[] = [];
    const ok = await runScenario(SCENARIOS.find((s) => s.id === "rollback")!,
      { api, approverApi: api, jobsEnabled: true }, (i, s) => { states[i] = s; });
    expect(states.map((s) => s.status)).toEqual(["passed", "passed", "passed", "passed"]);
    expect(states[2].detail).toContain("deploy v5-fault-crash: exit 1");
    expect(ok).toBe(true);
  });
});
