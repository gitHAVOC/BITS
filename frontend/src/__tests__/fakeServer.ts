// A tiny in-memory fake of the framework API for component tests.
type Handler = (url: URL, init: RequestInit) => { status?: number; body: unknown };

export function fakeFetch(routes: Record<string, Handler>, calls: { url: string; init: RequestInit }[] = []) {
  return (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://console.test");
    calls.push({ url: url.pathname + url.search, init });
    const key = `${(init.method ?? "GET").toUpperCase()} ${url.pathname}`;
    const handler = routes[key];
    const { status = 200, body } = handler ? handler(url, init) : { status: 404, body: { detail: `no route ${key}` } };
    return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  }) as typeof fetch;
}

export const CONFIG = {
  version: "1.2.0", auth_enabled: false, jobs_enabled: true, sample_app_url: "http://127.0.0.1:9000",
  weights: { impact: 0.35, complexity: 0.25, criticality: 0.25, history: 0.15 },
  thresholds: { HIGH: 70, MEDIUM: 40 },
  policy: { LOW: ["unit_tests", "configuration_validation"], MEDIUM: [], HIGH: [] },
  check_names: ["unit_tests", "configuration_validation", "dependency_validation", "integration_tests",
                "expanded_smoke_tests", "manual_approval"],
  validation_statuses: ["PASSED", "FAILED", "SKIPPED"],
  fault_modes: ["bad-health", "bad-version", "slow", "crash"], adapters: ["local", "artifact"],
  exit_codes: { deploy: { "0": "deployed and verified" }, validate: {}, rollback: {}, verify: {} },
};

export function preview(impact: number, complexity: number, criticality: number, history: number) {
  const total = impact * 35 + complexity * 25 + criticality * 25 + history * 15;
  const level = total >= 7000 ? "HIGH" : total >= 4000 ? "MEDIUM" : "LOW";
  return {
    factors: { impact, complexity, criticality, history },
    weights: CONFIG.weights,
    contributions: { impact: impact * 0.35, complexity: complexity * 0.25, criticality: criticality * 0.25, history: history * 0.15 },
    risk_score: total / 100, risk_level: level, thresholds: CONFIG.thresholds,
    policy: { risk_level: level, required_checks: ["unit_tests", "configuration_validation"], manual_approval_required: level === "HIGH" },
  };
}
