import { useState } from "react";
import { useApp } from "../context";
import { Card, JobView, Status } from "../components/ui";
import { runScenario, SCENARIOS, type Scenario, type StepState } from "../scenarios";
import type { Job } from "../types";

const KIND = { pending: "neutral", running: "busy", passed: "good", failed: "bad", skipped: "neutral" } as const;

export function ScenariosPage() {
  const { api, approverApi, config, refreshStatus } = useApp();
  const [states, setStates] = useState<Record<string, StepState[]>>({});
  const [running, setRunning] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [outcome, setOutcome] = useState<Record<string, boolean>>({});

  async function run(scenario: Scenario): Promise<boolean> {
    setRunning(scenario.id);
    setStates((s) => ({ ...s, [scenario.id]: scenario.steps.map(() => ({ status: "pending" })) }));
    const ok = await runScenario(
      scenario,
      { api, approverApi, jobsEnabled: Boolean(config?.jobs_enabled), onJob: setJob },
      (i, state) => setStates((s) => {
        const next = [...(s[scenario.id] ?? [])];
        next[i] = state;
        return { ...s, [scenario.id]: next };
      }),
    );
    setOutcome((o) => ({ ...o, [scenario.id]: ok }));
    setRunning(null);
    refreshStatus();
    return ok;
  }

  async function runAll() {
    for (const scenario of SCENARIOS) await run(scenario);
  }

  const passed = Object.values(outcome).filter(Boolean).length;
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Scenarios</h1>
          <p className="muted">End-to-end checks of the framework's claims. Each step uses the real API, and
            validation and deployment steps run the real scripts through the jobs API (a HIGH
            validation runs the smoke suite: about half a minute on a laptop, several minutes on the free
            hosted demo).</p>
        </div>
        <button type="button" className="primary" disabled={running !== null} onClick={runAll}>Run all</button>
      </div>
      {!config?.jobs_enabled && (
        <p className="note">Jobs are disabled on this server, so only the scenarios that need no scripts can run.
          Start the API with <code>JOBS_ENABLED=true</code>.</p>
      )}
      {Object.keys(outcome).length > 0 && (
        <p role="status">{passed} of {Object.keys(outcome).length} scenarios passed.</p>
      )}
      <div className="grid two">
        {SCENARIOS.map((scenario) => {
          const steps = states[scenario.id];
          const changeId = steps?.find((s) => s.changeId)?.changeId;
          return (
            <Card key={scenario.id} title={scenario.title} actions={
              <button type="button" disabled={running !== null} onClick={() => run(scenario)}>
                {running === scenario.id ? "Running..." : "Run"}
              </button>}>
              <p className="muted">{scenario.claim}</p>
              <ol className="steps">
                {scenario.steps.map((step, i) => {
                  const st = steps?.[i] ?? { status: "pending" as const };
                  return (
                    <li key={step.title}>
                      <Status kind={KIND[st.status]}>{step.title}</Status>
                      {st.detail && <div className={st.status === "failed" ? "error" : "muted"}>{st.detail}</div>}
                    </li>
                  );
                })}
              </ol>
              {outcome[scenario.id] !== undefined && (
                <p>{outcome[scenario.id] ? <Status kind="good">Scenario passed</Status> : <Status kind="bad">Scenario failed</Status>}
                  {changeId && <> · <a href={`#/changes/${changeId}`}>open change {changeId}</a></>}</p>
              )}
              {running === scenario.id && <JobView job={job} />}
            </Card>
          );
        })}
      </div>
    </div>
  );
}
