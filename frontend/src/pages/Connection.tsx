import { useState, type FormEvent } from "react";
import { errorText } from "../api";
import { useApp } from "../context";
import { Card, ErrorNote, Status } from "../components/ui";

export function ConnectionPage() {
  const { api, config, configError, keys, activeKey, addKey, removeKey, setActive, apiUp, target } = useApp();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const key = value.trim();
    if (!key) return;
    setBusy(true);
    try {
      const me = await api.withKey(key).whoami();
      addKey({ key, name: me.name, role: me.role });
      setValue("");
      setError(null);
    } catch (err) {
      setError(`Key rejected: ${errorText(err)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <h1>Connection</h1>
      <div className="grid two">
        <Card title="Backend">
          <dl className="facts">
            <dt>Framework API</dt>
            <dd>{apiUp === null ? "checking..." : apiUp ? <Status kind="good">reachable</Status> : <Status kind="bad">unreachable</Status>}</dd>
            <dt>Version</dt><dd>{config?.version ?? "?"}</dd>
            <dt>Authentication</dt>
            <dd>{config ? (config.auth_enabled ? "on (API key required)" : "off (development profile)") : "?"}</dd>
            <dt>Jobs (run validate.py / deploy.py)</dt>
            <dd>{config ? (config.jobs_enabled ? <Status kind="good">enabled</Status>
              : <Status kind="neutral">disabled: start the API with JOBS_ENABLED=true</Status>) : "?"}</dd>
            <dt>Deployment target</dt>
            <dd>
              {config?.sample_app_url}{" "}
              {target && (target.reachable
                ? <Status kind={target.status === "UP" ? "good" : "bad"}>{target.status} {target.version}</Status>
                : <Status kind="bad">unreachable</Status>)}
            </dd>
          </dl>
          <ErrorNote error={configError} />
        </Card>
        <Card title="API keys">
          {config && !config.auth_enabled && (
            <p className="muted">Authentication is off, so no key is needed. Every action runs as
              <code> dev-unauthenticated</code>.</p>
          )}
          <p className="muted">Keys stay in this tab's memory only. Add a submitter (or admin) key to
            work, and an approver key so HIGH-risk scenarios can approve. Create keys with
            <code> python scripts/manage_keys.py create --name you --role admin</code>.</p>
          <form onSubmit={submit} className="row">
            <label htmlFor="key" className="sr-only">API key</label>
            <input id="key" type="password" autoComplete="off" spellCheck={false} placeholder="bits_..."
                   value={value} onChange={(e) => setValue(e.target.value)} />
            <button type="submit" className="primary" disabled={busy || !value.trim()}>Add key</button>
          </form>
          <ErrorNote error={error} />
          {keys.length > 0 && (
            <table>
              <thead><tr><th scope="col">Active</th><th scope="col">Name</th><th scope="col">Role</th><th scope="col" /></tr></thead>
              <tbody>
                {keys.map((k) => (
                  <tr key={k.key}>
                    <td>
                      <input type="radio" name="active-key" checked={activeKey?.key === k.key}
                             onChange={() => setActive(k.key)} aria-label={`Use ${k.name}`} />
                    </td>
                    <td>{k.name}</td>
                    <td>{k.role}</td>
                    <td><button type="button" className="ghost" onClick={() => removeKey(k.key)}>Forget</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>
    </div>
  );
}
