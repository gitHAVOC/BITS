import { useEffect, useState } from "react";
import { errorText } from "../api";
import { useApp } from "../context";
import { Card, ErrorNote, JobView, ResultStatus, Status, when } from "../components/ui";
import type { Job } from "../types";

export function TargetPage() {
  const { api, target, config, refreshStatus } = useApp();
  return (
    <div className="stack">
      <h1>Deployment target</h1>
      <div className="grid two">
        <Card title="Sample application" actions={<button type="button" onClick={refreshStatus}>Refresh</button>}>
          {!target ? <p className="muted">Unknown (needs a key, or the API is down).</p> : (
            <dl className="facts">
              <dt>URL</dt><dd>{target.url}</dd>
              <dt>Reachable</dt><dd>{target.reachable ? <Status kind="good">yes</Status> : <Status kind="bad">no {target.error ?? ""}</Status>}</dd>
              <dt>Status</dt><dd><ResultStatus value={target.status === "UP" ? "PASSED" : target.status ? "FAILED" : null} /> {target.status}</dd>
              <dt>Reports version</dt><dd>{target.version ?? "?"}</dd>
              <dt>Deployed version (version file)</dt><dd>{target.deployed_version}</dd>
            </dl>
          )}
          {target && !target.reachable && (
            <p className="note">Start it with <code>make run-sample</code> from the repository root.</p>
          )}
        </Card>
        <Card title="Version history (data/version_history.txt)">
          {target && target.history.length > 0 ? (
            <table>
              <thead><tr><th scope="col">When</th><th scope="col">Action</th><th scope="col">Versions</th><th scope="col">Result</th></tr></thead>
              <tbody>
                {target.history.map((h) => (
                  <tr key={h.at + h.action}>
                    <td className="nowrap">{when(h.at)}</td><td>{h.action}</td><td><code>{h.transition}</code></td>
                    <td><ResultStatus value={h.result.startsWith("SUCCESS") ? "SUCCESS" : h.result.startsWith("UNVERIFIED") ? "UNVERIFIED" : "FAILED"} />
                      <div className="muted small">{h.result}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="muted">No deployments yet.</p>}
        </Card>
      </div>
      <JobsCard api={api} jobsEnabled={Boolean(config?.jobs_enabled)} />
    </div>
  );
}

function JobsCard({ api, jobsEnabled }: { api: ReturnType<typeof useApp>["api"]; jobsEnabled: boolean }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [open, setOpen] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const load = () => api.jobs().then((j) => { setJobs(j); setError(null); }).catch((e) => setError(errorText(e)));
    load();
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [api]);
  return (
    <Card title="Recent jobs">
      {!jobsEnabled && <p className="muted">Jobs are disabled on this server.</p>}
      <ErrorNote error={error} />
      {jobs.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead><tr><th scope="col" className="num">Job</th><th scope="col">Kind</th><th scope="col">Change</th>
              <th scope="col">Status</th><th scope="col">Exit</th><th scope="col">By</th><th scope="col" /></tr></thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.id}>
                  <td className="num">{j.id}</td><td>{j.kind}</td>
                  <td>{j.change_id ? <a href={`#/changes/${j.change_id}`}>{j.change_id}</a> : ""}</td>
                  <td><ResultStatus value={j.status} /></td>
                  <td>{j.exit_code ?? ""} <span className="muted">{j.meaning ?? ""}</span></td>
                  <td>{j.actor}</td>
                  <td><button type="button" className="ghost" onClick={() => api.job(j.id).then(setOpen)}>Output</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <JobView job={open} />
    </Card>
  );
}
