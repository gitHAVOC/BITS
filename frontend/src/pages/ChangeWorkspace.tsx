// Everything you can do to one change: inspect, reassess, validate, approve, gate, deploy,
// record pipeline runs, and read the audit trail.
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { errorText } from "../api";
import { go, usePermissions, useApp } from "../context";
import { FactorInputs, PreviewPanel, usePreview } from "../components/RiskForm";
import {
  Card, Contributions, ErrorNote, JobView, ResultStatus, RiskMeter, Status, TierBadge, when,
} from "../components/ui";
import { nextVersion } from "../scenarios";
import type {
  Approval, AuditEvent, Breakdown, Change, Factors, Gate, Job, PipelineRun, ValidationRow,
} from "../types";

const TABS = [
  ["overview", "Overview"],
  ["validate", "Validate"],
  ["approve", "Approve"],
  ["deploy", "Gate & deploy"],
  ["pipeline", "Pipeline runs"],
  ["audit", "Audit trail"],
] as const;
type TabId = (typeof TABS)[number][0];

interface Data {
  change: Change;
  breakdown: Breakdown;
  gate: Gate;
  validations: ValidationRow[];
  approvals: Approval[];
  pipelines: PipelineRun[];
  audit: AuditEvent[];
}

export function ChangeWorkspace({ id, tab }: { id: number; tab: string }) {
  const { api } = useApp();
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const {admin, register, decide} = usePermissions();
  const tabs = TABS.filter(([t]) => admin || t === "overview" ||
    (t === "approve" && decide) || (t === "validate" && register));
  const active = (tabs.find(([t]) => t === tab)?.[0] ?? "overview") as TabId;

  useEffect(() => {
    if (active !== tab) window.location.replace("#/changes/" + id + "/overview");
  }, [active, tab, id]);

  const reload = useCallback(async () => {
    try {
      const [change, breakdown, gate, validations, approvals, pipelines, audit] = await Promise.all([
        api.change(id), api.breakdown(id), api.gate(id), register ? api.validations(id) : [], decide ? api.approvals(id) : [],
        admin ? api.pipelines(id) : [], admin ? api.audit(id) : [],
      ]);
      setData({ change, breakdown, gate, validations, approvals, pipelines, audit });
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  }, [api, id, admin, register, decide]);

  useEffect(() => {
    reload();
    const timer = setInterval(reload, 6000);
    return () => clearInterval(timer);
  }, [reload]);

  if (!data) return error ? <ErrorNote error={error} /> : <p className="muted">Loading change {id}...</p>;
  const { change, gate } = data;

  return (
    <div className="stack">
      <div className="page-head"><a href="#/changes">&larr; All changes</a>
        {admin && <a download={"change-"+id+".json"} href={"data:application/json;charset=utf-8,"+encodeURIComponent(JSON.stringify(data,null,2))}>Download change evidence</a>}
      </div>
      <div className="page-head">
        <div>
          <h1>{change.title}</h1>
          <p className="muted">
            Change {change.id} · <TierBadge level={change.risk_level} /> · score {change.risk_score.toFixed(2)} ·
            gate {gate.allowed ? <Status kind="good">open</Status> : <Status kind="bad">closed</Status>}
          </p>
        </div>
      </div>
      <nav className="tabs" aria-label="Change sections">
        {tabs.map(([t, label]) => (
          <a key={t} href={`#/changes/${id}/${t}`} aria-current={active === t ? "page" : undefined}>{label}</a>
        ))}
      </nav>
      <ErrorNote error={error} />
      {active === "overview" && <OverviewTab data={data} reload={reload} />}
      {active === "validate" && <ValidateTab data={data} reload={reload} />}
      {active === "approve" && <ApproveTab data={data} reload={reload} />}
      {active === "deploy" && <DeployTab data={data} reload={reload} />}
      {active === "pipeline" && <PipelineTab data={data} reload={reload} />}
      {active === "audit" && <AuditTab data={data} />}
    </div>
  );
}

type TabProps = { data: Data; reload: () => Promise<void> };

function GateCard({ gate }: { gate: Gate }) {
  return (
    <Card title="Deployment gate">
      <p>{gate.allowed ? <Status kind="good">Open: deployment allowed</Status> : <Status kind="bad">Closed</Status>}</p>
      {gate.reasons.length > 0 && <ul className="reasons">{gate.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
      <table>
        <thead><tr><th scope="col">Required check</th><th scope="col">Gate view</th></tr></thead>
        <tbody>
          {gate.required.map((c) => (
            <tr key={c}>
              <td><code>{c}</code></td>
              <td>
                {c === "manual_approval"
                  ? (gate.approval_required
                    ? <ResultStatus value={gate.approval?.decision ?? "missing"} />
                    : <Status kind="neutral">not required</Status>)
                  : gate.passed.includes(c) ? <Status kind="good">PASSED</Status>
                  : gate.failed.includes(c) ? <Status kind="bad">FAILED</Status>
                  : <Status kind="neutral">missing</Status>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function OverviewTab({ data, reload }: TabProps) {
  const { api } = useApp();
  const {admin} = usePermissions();
  const { change, breakdown } = data;
  const [factors, setFactors] = useState<Factors>({
    impact: change.impact, complexity: change.complexity, criticality: change.criticality, history: change.history,
  });
  const { preview, error: previewError } = usePreview(factors,change.change_type,change.id);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function reassess(e: FormEvent) {
    e.preventDefault();
    try {
      const r = await api.reassess(change.id, factors);
      setResult(`Now ${r.risk_level} (${r.risk_score.toFixed(2)}), was ${r.previous_risk_level}. ` +
        (r.invalidated_checks.length ? `Invalidated: ${r.invalidated_checks.join(", ")}.` : "No results invalidated."));
      setError(null);
      await reload();
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <div className="grid two">
      <Card title="Risk assessment">
        <p>{change.description}</p>
        <p className="muted">{[change.change_type, change.environment, change.component].filter(Boolean).join(" · ")}</p>
        {breakdown.policy?.reasons && <details><summary>Validation decisions · policy {breakdown.policy.revision}</summary>
          {Object.entries(breakdown.policy.reasons).map(([check,reason])=><p key={check}><code>{check}</code> · {reason}</p>)}
        </details>}
        <RiskMeter score={breakdown.risk_score} thresholds={breakdown.thresholds} />
        <Contributions breakdown={breakdown} />
        <p className="muted">Created {when(change.created_at)}</p>
      </Card>
      <GateCard gate={data.gate} />
      {admin && <>
      <Card title="Reassess">
        <p className="muted">Raising the tier invalidates earlier results for the checks the new tier adds.</p>
        <form onSubmit={reassess} className="stack">
          <FactorInputs factors={factors} onChange={setFactors} />
          <button type="submit" className="primary">Reassess</button>
        </form>
        {result && <p role="status">{result}</p>}
        <ErrorNote error={error} />
      </Card>
      <Card title="Preview of the new factors">
        <PreviewPanel preview={preview} error={previewError} />
      </Card>
      </>}
    </div>
  );
}

function useJobRunner(reload: () => Promise<void>) {
  const { api } = useApp();
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = job !== null && (job.status === "queued" || job.status === "running");
  const run = useCallback(async (body: Parameters<typeof api.runJob>[0]) => {
    setError(null);
    try {
      await api.runJob(body, setJob);
    } catch (err) {
      setError(errorText(err));
    } finally {
      await reload();
    }
  }, [api, reload]);
  return { job, error, busy, run };
}

function JobsDisabledNote() {
  const { config } = useApp();
  if (config?.jobs_enabled) return null;
  return (
    <p className="note">Jobs are disabled on this server, so the console cannot run the scripts. Start
      the API with <code>JOBS_ENABLED=true</code> (or <code>make console-stack</code>). You can still
      record results by hand below.</p>
  );
}

function ValidateTab({ data, reload }: TabProps) {
  const { api, config } = useApp();
  const {admin} = usePermissions();
  const { change, validations } = data;
  const [mode, setMode] = useState<"risk-based" | "conventional">("risk-based");
  const [inject, setInject] = useState<string[]>([]);
  const runner = useJobRunner(reload);
  const runnable = (config?.check_names ?? []).filter((c) => c !== "manual_approval");
  const policyChecks = data.gate.required;
  const [manual, setManual] = useState({ check_name: policyChecks[0] ?? "unit_tests", status: "PASSED", evidence: "" });
  const [manualError, setManualError] = useState<string | null>(null);

  async function recordManual(e: FormEvent) {
    e.preventDefault();
    try {
      await api.recordValidation(change.id, { ...manual, evidence: manual.evidence || null });
      setManualError(null);
      await reload();
    } catch (err) {
      setManualError(errorText(err));
    }
  }

  return (
    <div className="grid two">
      <Card title="Run validation (scripts/validate.py)">
        <JobsDisabledNote />
        <fieldset>
          <legend>Mode</legend>
          <label><input type="radio" name="mode" checked={mode === "risk-based"} onChange={() => setMode("risk-based")} />
            {" "}Risk-based: {change.risk_level} plus change type requirements ({policyChecks.filter((c) => c !== "manual_approval").length})</label>
          <label><input type="radio" name="mode" checked={mode === "conventional"} onChange={() => setMode("conventional")} />
            {" "}Conventional: all checks (Experiment A baseline)</label>
        </fieldset>
        {admin && <fieldset>
          <legend>Inject a defect (test-only)</legend>
          <p className="muted">The named check runs, then is forced to FAIL. A defect in a check the
            tier does not run is not detected: that is the trade-off being tested.</p>
          {runnable.map((c) => (
            <label key={c} className="check">
              <input type="checkbox" checked={inject.includes(c)}
                     onChange={(e) => setInject(e.target.checked ? [...inject, c] : inject.filter((x) => x !== c))} />
              {" "}<code>{c}</code>{policyChecks.includes(c) ? "" : <span className="muted"> (outside policy)</span>}
            </label>
          ))}
        </fieldset>}
        <button type="button" className="primary" disabled={!config?.jobs_enabled || runner.busy}
                onClick={() => runner.run({ kind: "validate", change_id: change.id, mode, inject_failure: inject })}>
          {runner.busy ? "Running..." : "Run validation"}
        </button>
        <ErrorNote error={runner.error} />
        <JobView job={runner.job} />
      </Card>
      <Card title="Results">
        <div className="table-wrap">
          <table>
            <thead><tr><th scope="col">Check</th><th scope="col">Status</th><th scope="col" className="num">ms</th>
              <th scope="col">Mode</th><th scope="col">Evidence</th></tr></thead>
            <tbody>
              {validations.length === 0 && <tr><td colSpan={5} className="muted">No results yet.</td></tr>}
              {validations.map((v) => (
                <tr key={v.id} className={v.invalidated_at ? "invalidated" : undefined}>
                  <td><code>{v.check_name}</code>{v.invalidated_at && <div className="muted">invalidated</div>}</td>
                  <td><ResultStatus value={v.status} /></td>
                  <td className="num">{v.duration_ms ?? ""}</td>
                  <td>{v.mode ?? "manual"}</td>
                  <td>{v.evidence ? <details><summary>show</summary><pre className="log small">{v.evidence}</pre></details> : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {admin && <><h3>Record a result by hand</h3>
        <form onSubmit={recordManual} className="row wrap">
          <label>Check{" "}
            <select value={manual.check_name} onChange={(e) => setManual({ ...manual, check_name: e.target.value })}>
              {policyChecks.map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          <label>Status{" "}
            <select value={manual.status} onChange={(e) => setManual({ ...manual, status: e.target.value })}>
              {(config?.validation_statuses ?? ["PASSED", "FAILED", "SKIPPED"]).map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          <label className="grow">Evidence{" "}
            <input value={manual.evidence} maxLength={2000} onChange={(e) => setManual({ ...manual, evidence: e.target.value })} />
          </label>
          <button type="submit">Record</button>
        </form>
        <ErrorNote error={manualError} /></>}
      </Card>
    </div>
  );
}

function ApproveTab({ data, reload }: TabProps) {
  const { approverApi, config, keys } = useApp();
  const { change, approvals, gate } = data;
  const [decision, setDecision] = useState("APPROVED");
  const [justification, setJustification] = useState("");
  const [onBehalfOf, setOnBehalfOf] = useState("");
  const [error, setError] = useState<string | null>(null);
  const approver = keys.find((k) => k.role === "approver") ?? keys.find((k) => k.role === "admin");

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await approverApi.approve(change.id, {
        decision, justification: justification || undefined,
        approver: config?.auth_enabled ? undefined : (onBehalfOf || "console-user"),
        on_behalf_of: config?.auth_enabled && onBehalfOf ? onBehalfOf : undefined,
      });
      setError(null);
      setJustification("");
      await reload();
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <div className="grid two">
      <Card title="Record a decision">
        {!gate.approval_required && <p className="note">This change is {change.risk_level}: the gate does not
          need an approval. You can still record one.</p>}
        <p className="muted">
          {config?.auth_enabled
            ? approver ? <>Recorded as <strong>{approver.name}</strong> ({approver.role} key): the approver is the key, not a typed name.</>
              : "Add an approver or admin key on the Connection page."
            : "Authentication is off: the name below is recorded as the approver."}
        </p>
        <form onSubmit={submit} className="stack">
          <fieldset className="row">
            <legend>Decision</legend>
            {["APPROVED", "REJECTED"].map((d) => (
              <label key={d}><input type="radio" name="decision" checked={decision === d} onChange={() => setDecision(d)} /> {d}</label>
            ))}
          </fieldset>
          <label htmlFor="just">Justification {decision === "REJECTED" && <span className="muted">(required)</span>}</label>
          <textarea id="just" rows={3} maxLength={2000} value={justification} required={decision === "REJECTED"}
                    onChange={(e) => setJustification(e.target.value)} />
          <label htmlFor="obo">{config?.auth_enabled ? "On behalf of (optional)" : "Approver name"}</label>
          <input id="obo" maxLength={100} value={onBehalfOf} onChange={(e) => setOnBehalfOf(e.target.value)} />
          <button type="submit" className="primary">Submit decision</button>
        </form>
        <ErrorNote error={error} />
      </Card>
      <Card title="Approval history">
        {approvals.length === 0 ? <p className="muted">None.</p> : (
          <ul className="timeline">
            {approvals.map((a) => (
              <li key={a.id}>
                <ResultStatus value={a.decision} /> by <strong>{a.approver}</strong>
                {a.on_behalf_of && <> for {a.on_behalf_of}</>} <span className="muted">{when(a.created_at)}</span>
                {a.invalidated_at && <span className="muted"> (invalidated by a reassessment)</span>}
                {a.justification && <div>{a.justification}</div>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function DeployTab({ data, reload }: TabProps) {
  const { api, config, target, activeKey, refreshStatus } = useApp();
  const { change, gate } = data;
  const [version, setVersion] = useState("");
  const [fault, setFault] = useState("");
  const [adapter, setAdapter] = useState<"local" | "artifact">("local");
  const [force, setForce] = useState(false);
  const [reason, setReason] = useState("");
  const [overrideMsg, setOverrideMsg] = useState<string | null>(null);
  const after = useCallback(async () => { await reload(); refreshStatus(); }, [reload, refreshStatus]);
  const runner = useJobRunner(after);
  const canForce = !config?.auth_enabled || activeKey?.role === "admin";

  useEffect(() => { nextVersion(api).then(setVersion).catch(() => setVersion("v2")); }, [api, target?.deployed_version]);

  async function recordOverride() {
    try {
      await api.override(change.id, reason);
      setOverrideMsg("GATE_OVERRIDDEN recorded in the audit trail (the gate itself stays closed).");
    } catch (err) {
      setOverrideMsg(errorText(err));
    }
  }

  const exits = config?.exit_codes.deploy ?? {};
  return (
    <div className="grid two">
      <GateCard gate={gate} />
      <Card title="Deploy (scripts/deploy.py)">
        <JobsDisabledNote />
        <div className="stack">
          <label htmlFor="version">Version</label>
          <input id="version" value={version} maxLength={40} pattern="[A-Za-z0-9][A-Za-z0-9._-]*"
                 onChange={(e) => setVersion(e.target.value)} />
          <label htmlFor="fault">Release quality</label>
          <select id="fault" value={fault} onChange={(e) => setFault(e.target.value)}>
            <option value="">Healthy build</option>
            {(config?.fault_modes ?? []).map((f) => <option key={f} value={f}>Faulty build: {f}</option>)}
          </select>
          <label htmlFor="adapter">Adapter</label>
          <select id="adapter" value={adapter} onChange={(e) => setAdapter(e.target.value as "local" | "artifact")}>
            <option value="local">local (version file)</option>
            <option value="artifact">artifact (needs packaged releases)</option>
          </select>
          {!gate.allowed && (
            <fieldset>
              <legend>Gate is closed</legend>
              <label><input type="checkbox" checked={force} disabled={!canForce} onChange={(e) => setForce(e.target.checked)} />
                {" "}Force past the gate (admin only, audited)</label>
              {force && <input aria-label="Override reason" placeholder="Reason (at least 10 characters)" value={reason}
                               minLength={10} maxLength={500} onChange={(e) => setReason(e.target.value)} />}
            </fieldset>
          )}
          <div className="row wrap">
            <button type="button" className="primary" disabled={!config?.jobs_enabled || runner.busy || !version || (force && reason.length < 10)}
                    onClick={() => runner.run({ kind: "deploy", change_id: change.id, version, fault: fault || null, adapter,
                                                force: force || undefined, reason: force ? reason : undefined })}>
              Deploy {fault ? `${version}-fault-${fault}` : version}
            </button>
            <button type="button" disabled={!config?.jobs_enabled || runner.busy}
                    onClick={() => runner.run({ kind: "verify", adapter })}>Verify target</button>
            <button type="button" disabled={!config?.jobs_enabled || runner.busy}
                    onClick={() => runner.run({ kind: "rollback", adapter })}>Roll back</button>
          </div>
          <details>
            <summary>What the exit codes mean</summary>
            <ul>{Object.entries(exits).map(([code, meaning]) => <li key={code}><code>{code}</code>: {meaning}</li>)}</ul>
          </details>
          <ErrorNote error={runner.error} />
          <JobView job={runner.job} />
        </div>
      </Card>
      <Card title="Target">
        {target ? (
          <dl className="facts">
            <dt>URL</dt><dd>{target.url}</dd>
            <dt>Health</dt>
            <dd>{target.reachable ? <ResultStatus value={target.status === "UP" ? "PASSED" : "FAILED"} /> : <Status kind="bad">unreachable</Status>}
              {" "}{target.status ?? ""} {target.http_status ? `(HTTP ${target.http_status})` : ""}</dd>
            <dt>Reports version</dt><dd>{target.version ?? "?"}</dd>
            <dt>Deployed version</dt><dd>{target.deployed_version}</dd>
          </dl>
        ) : <p className="muted">Unknown.</p>}
      </Card>
      {!gate.allowed && canForce && (
        <Card title="Record an override only">
          <p className="muted">Writes GATE_OVERRIDDEN to the audit trail without deploying.</p>
          <div className="row">
            <input aria-label="Override reason" placeholder="Reason (at least 10 characters)" value={reason}
                   onChange={(e) => setReason(e.target.value)} />
            <button type="button" disabled={reason.length < 10} onClick={recordOverride}>Record override</button>
          </div>
          {overrideMsg && <p role="status">{overrideMsg}</p>}
        </Card>
      )}
    </div>
  );
}

const PIPELINE_FIELDS: [string, string[]][] = [
  ["build_status", ["SUCCESS", "FAILED", "ABORTED", "UNSTABLE", "NOT_STARTED"]],
  ["approval_status", ["NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED"]],
  ["deployment_status", ["NOT_STARTED", "SUCCESS", "FAILED", "SKIPPED", "BLOCKED"]],
  ["verification_status", ["NOT_STARTED", "PASSED", "FAILED", "SKIPPED"]],
  ["rollback_status", ["NOT_REQUIRED", "ATTEMPTED", "SUCCESS", "FAILED"]],
];

function PipelineTab({ data, reload }: TabProps) {
  const { api } = useApp();
  const [form, setForm] = useState<Record<string, string>>(
    Object.fromEntries(PIPELINE_FIELDS.map(([k, v]) => [k, v[0]])));
  const [details, setDetails] = useState("Recorded from the test console");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api.recordPipeline(data.change.id, { ...form, details });
      setError(null);
      await reload();
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <div className="grid two">
      <Card title="Record a pipeline run">
        <p className="muted">What Jenkins posts once per build in <code>post {"{ always }"}</code>.</p>
        <form onSubmit={submit} className="stack">
          {PIPELINE_FIELDS.map(([name, options]) => (
            <label key={name} className="row spread">{name}
              <select value={form[name]} onChange={(e) => setForm({ ...form, [name]: e.target.value })}>
                {options.map((o) => <option key={o}>{o}</option>)}
              </select>
            </label>
          ))}
          <label htmlFor="details">Details</label>
          <input id="details" maxLength={2000} value={details} onChange={(e) => setDetails(e.target.value)} />
          <button type="submit" className="primary">Record run</button>
        </form>
        <ErrorNote error={error} />
      </Card>
      <Card title="Pipeline history">
        {data.pipelines.length === 0 ? <p className="muted">None.</p> : (
          <ul className="timeline">
            {data.pipelines.map((p) => (
              <li key={p.id}>
                <div className="muted">{when(p.created_at)}{p.duration_ms ? ` · ${(p.duration_ms / 1000).toFixed(1)} s` : ""}</div>
                Build <ResultStatus value={p.build_status} /> · Deploy <ResultStatus value={p.deployment_status} /> ·
                Verify <ResultStatus value={p.verification_status} /> · Rollback <ResultStatus value={p.rollback_status} />
                {p.details && <div className="muted">{p.details}</div>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function AuditTab({ data }: { data: Data }) {
  return (
    <Card title="Audit trail (append-only)">
      <div className="table-wrap">
        <table>
          <thead><tr><th scope="col">When</th><th scope="col">Event</th><th scope="col">Actor</th><th scope="col">Details</th></tr></thead>
          <tbody>
            {data.audit.map((e) => (
              <tr key={e.id}>
                <td className="nowrap">{when(e.created_at)}</td>
                <td><code>{e.event}</code></td>
                <td>{e.actor}</td>
                <td className="details">{e.details}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted"><button type="button" className="link" onClick={() => go("changes")}>Back to changes</button></p>
    </Card>
  );
}
