// End-to-end scenarios the console can run against a live framework. Each step calls the
// real API (and, for validation and deployment, the real scripts through the jobs API) and
// checks one expectation. They mirror the claims the framework makes.
import { Api } from "./api";
import type { Factors, Job } from "./types";

export interface ScenarioContext {
  api: Api; // submitter-capable client (active key)
  approverApi: Api; // approver-capable client (falls back to api)
  jobsEnabled: boolean;
  onJob?: (job: Job) => void;
}

export interface StepResult {
  detail: string;
  changeId?: number;
}

export interface Step {
  title: string;
  run: (ctx: ScenarioContext, state: Record<string, unknown>) => Promise<StepResult>;
}

export interface Scenario {
  id: string;
  title: string;
  claim: string;
  needsJobs: boolean;
  steps: Step[];
}

export class ExpectationError extends Error {}

export function expectThat(condition: boolean, message: string): void {
  if (!condition) throw new ExpectationError(message);
}

const LOW: Factors = { impact: 20, complexity: 20, criticality: 20, history: 20 };
const MEDIUM: Factors = { impact: 60, complexity: 50, criticality: 50, history: 40 };
const HIGH: Factors = { impact: 95, complexity: 90, criticality: 95, history: 90 };

async function createChange(ctx: ScenarioContext, state: Record<string, unknown>, title: string,
                            factors: Factors, expectedTier: string): Promise<StepResult> {
  const created = await ctx.api.createChange({ title, description: `Console scenario: ${title}`, ...factors });
  expectThat(created.risk_level === expectedTier, `expected ${expectedTier}, got ${created.risk_level}`);
  state.changeId = created.change_id;
  return { detail: `change ${created.change_id}: score ${created.risk_score}, ${created.risk_level}`,
           changeId: created.change_id };
}

async function validate(ctx: ScenarioContext, state: Record<string, unknown>, expectedExit: number,
                        inject: string[] = []): Promise<StepResult> {
  const job = await ctx.api.runJob(
    { kind: "validate", change_id: state.changeId as number, inject_failure: inject }, ctx.onJob);
  expectThat(job.exit_code === expectedExit,
             `validate.py exited ${job.exit_code} (${job.meaning}); expected ${expectedExit}`);
  return { detail: `validate.py exit ${job.exit_code}: ${job.meaning}` };
}

export async function nextVersion(api: Api): Promise<string> {
  const target = await api.target();
  const match = /^v(\d+)/.exec(target.deployed_version || "v1");
  return `v${(match ? Number(match[1]) : 1) + 1}`;
}

async function deploy(ctx: ScenarioContext, state: Record<string, unknown>, expectedExit: number,
                      fault: string | null = null): Promise<StepResult> {
  const version = await nextVersion(ctx.api);
  const before = (await ctx.api.target()).deployed_version;
  state.previousVersion = before;
  state.version = fault ? `${version}-fault-${fault}` : version;
  const job = await ctx.api.runJob(
    { kind: "deploy", change_id: state.changeId as number, version, fault }, ctx.onJob);
  expectThat(job.exit_code === expectedExit,
             `deploy.py exited ${job.exit_code} (${job.meaning}); expected ${expectedExit}`);
  return { detail: `deploy ${state.version}: exit ${job.exit_code}, ${job.meaning}` };
}

export const SCENARIOS: Scenario[] = [
  {
    id: "boundary",
    title: "Exact tier boundary",
    claim: "A score of exactly 70.00 is HIGH (integer arithmetic; v1.1's floats said MEDIUM).",
    needsJobs: false,
    steps: [
      {
        title: "Preview factors 92, 56, 79, 27",
        run: async ({ api }) => {
          const p = await api.preview({ impact: 92, complexity: 56, criticality: 79, history: 27 });
          expectThat(p.risk_score === 70 && p.risk_level === "HIGH",
                     `got ${p.risk_score} ${p.risk_level}`);
          return { detail: `score ${p.risk_score.toFixed(2)} is ${p.risk_level}` };
        },
      },
      {
        title: "Preview factors 51, 15, 55, 31",
        run: async ({ api }) => {
          const p = await api.preview({ impact: 51, complexity: 15, criticality: 55, history: 31 });
          expectThat(p.risk_score === 40 && p.risk_level === "MEDIUM",
                     `got ${p.risk_score} ${p.risk_level}`);
          return { detail: `score ${p.risk_score.toFixed(2)} is ${p.risk_level}` };
        },
      },
    ],
  },
  {
    id: "low-happy",
    title: "LOW change: validate and deploy",
    claim: "A LOW change runs only its two checks, opens the gate and deploys.",
    needsJobs: true,
    steps: [
      { title: "Register a LOW change", run: (c, s) => createChange(c, s, "Console LOW change", LOW, "LOW") },
      { title: "Run risk-based validation (expect exit 0)", run: (c, s) => validate(c, s, 0) },
      {
        title: "Only the LOW checks ran",
        run: async ({ api }, s) => {
          const rows = await api.validations(s.changeId as number);
          const names = [...new Set(rows.map((r) => r.check_name))].sort();
          expectThat(names.join() === "configuration_validation,unit_tests", `ran ${names.join(", ")}`);
          return { detail: `checks recorded: ${names.join(", ")}` };
        },
      },
      {
        title: "Gate is open",
        run: async ({ api }, s) => {
          const gate = await api.gate(s.changeId as number);
          expectThat(gate.allowed, `gate closed: ${gate.reasons.join("; ")}`);
          return { detail: "gate open" };
        },
      },
      { title: "Deploy the next version (expect exit 0)", run: (c, s) => deploy(c, s, 0) },
      {
        title: "Target serves the new version",
        run: async ({ api }, s) => {
          const t = await api.target();
          expectThat(t.version === s.version && t.status === "UP", `target reports ${t.status} ${t.version}`);
          return { detail: `target UP on ${t.version}` };
        },
      },
    ],
  },
  {
    id: "high-approval",
    title: "HIGH change: gate blocks until approved",
    claim: "A HIGH change cannot be deployed until every check passed and an approver said yes.",
    needsJobs: true,
    steps: [
      { title: "Register a HIGH change", run: (c, s) => createChange(c, s, "Console HIGH change", HIGH, "HIGH") },
      { title: "Run validation incl. smoke tests (expect exit 0)", run: (c, s) => validate(c, s, 0) },
      { title: "Deploy without approval (expect exit 3, refused)", run: (c, s) => deploy(c, s, 3) },
      {
        title: "Approve as an approver",
        run: async ({ approverApi }, s) => {
          const a = await approverApi.approve(s.changeId as number, {
            decision: "APPROVED", justification: "Approved from the test console", approver: "console-approver" });
          return { detail: `approval ${a.id} by ${a.approver}` };
        },
      },
      {
        title: "Gate is now open",
        run: async ({ api }, s) => {
          const gate = await api.gate(s.changeId as number);
          expectThat(gate.allowed, `gate closed: ${gate.reasons.join("; ")}`);
          return { detail: "gate open" };
        },
      },
      { title: "Deploy (expect exit 0)", run: (c, s) => deploy(c, s, 0) },
    ],
  },
  {
    id: "rollback",
    title: "Faulty release is rolled back",
    claim: "Post-deployment verification catches a crashing release and restores the previous one.",
    needsJobs: true,
    steps: [
      { title: "Register a LOW change", run: (c, s) => createChange(c, s, "Console faulty release", LOW, "LOW") },
      { title: "Validate (expect exit 0)", run: (c, s) => validate(c, s, 0) },
      { title: "Deploy a crashing build (expect exit 1, rolled back)", run: (c, s) => deploy(c, s, 1, "crash") },
      {
        title: "Target is healthy on the previous version",
        run: async ({ api }, s) => {
          const t = await api.target();
          expectThat(t.status === "UP" && t.version === s.previousVersion,
                     `target reports ${t.status} ${t.version}, expected ${s.previousVersion}`);
          return { detail: `target UP on ${t.version}` };
        },
      },
    ],
  },
  {
    id: "defects",
    title: "Defect detection depends on the tier",
    claim: "An integration defect is caught for a MEDIUM change but missed for a LOW one (the trade-off).",
    needsJobs: true,
    steps: [
      { title: "Register a MEDIUM change", run: (c, s) => createChange(c, s, "Console defect MEDIUM", MEDIUM, "MEDIUM") },
      {
        title: "Validate with an injected integration defect (expect exit 1)",
        run: (c, s) => validate(c, s, 1, ["integration_tests"]),
      },
      {
        title: "Gate reports the failed check",
        run: async ({ api }, s) => {
          const gate = await api.gate(s.changeId as number);
          expectThat(gate.failed.includes("integration_tests"), `failed: ${gate.failed.join(", ") || "none"}`);
          return { detail: `gate closed, failed: ${gate.failed.join(", ")}` };
        },
      },
      { title: "Register a LOW change", run: (c, s) => createChange(c, s, "Console defect LOW", LOW, "LOW") },
      {
        title: "Same defect on LOW is not detected (expect exit 0)",
        run: async (c, s) => {
          const r = await validate(c, s, 0, ["integration_tests"]);
          return { detail: `${r.detail}; integration_tests is not in the LOW policy, so the defect escapes` };
        },
      },
    ],
  },
  {
    id: "reassess",
    title: "Raising the tier invalidates results",
    claim: "Moving a change from LOW to MEDIUM requires the checks MEDIUM adds before it can deploy.",
    needsJobs: true,
    steps: [
      { title: "Register a LOW change", run: (c, s) => createChange(c, s, "Console reassess", LOW, "LOW") },
      { title: "Validate (expect exit 0)", run: (c, s) => validate(c, s, 0) },
      {
        title: "Reassess to MEDIUM",
        run: async ({ api }, s) => {
          const r = await api.reassess(s.changeId as number, MEDIUM);
          expectThat(r.risk_level === "MEDIUM", `now ${r.risk_level}`);
          return { detail: `now ${r.risk_level}; invalidated: ${r.invalidated_checks.join(", ") || "none"}` };
        },
      },
      {
        title: "Gate needs the added checks",
        run: async ({ api }, s) => {
          const gate = await api.gate(s.changeId as number);
          const missing = gate.missing.join(",");
          expectThat(!gate.allowed && missing === "dependency_validation,integration_tests",
                     `allowed=${gate.allowed}, missing=${missing}`);
          return { detail: `missing: ${gate.missing.join(", ")}; still passed: ${gate.passed.join(", ")}` };
        },
      },
    ],
  },
];

export type StepState = { status: "pending" | "running" | "passed" | "failed" | "skipped"; detail?: string; changeId?: number };

/** Run one scenario, reporting each step's state; stops at the first failed step. */
export async function runScenario(scenario: Scenario, ctx: ScenarioContext,
                                  report: (index: number, state: StepState) => void): Promise<boolean> {
  const state: Record<string, unknown> = {};
  if (scenario.needsJobs && !ctx.jobsEnabled) {
    scenario.steps.forEach((_, i) => report(i, { status: "skipped", detail: "jobs are disabled on the server" }));
    return false;
  }
  for (let i = 0; i < scenario.steps.length; i++) {
    report(i, { status: "running" });
    try {
      const result = await scenario.steps[i].run(ctx, state);
      report(i, { status: "passed", ...result });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      report(i, { status: "failed", detail: message, changeId: state.changeId as number | undefined });
      for (let j = i + 1; j < scenario.steps.length; j++) report(j, { status: "skipped", detail: "not run" });
      return false;
    }
  }
  return true;
}
