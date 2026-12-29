import { useState, type FormEvent } from "react";
import { errorText } from "../api";
import { DEFAULT_API_BASE, go, useApp } from "../context";
import { Card, ErrorNote, Status } from "../components/ui";

export function ConnectionPage() {
  const { api, config, configError, keys, activeKey, addKey, removeKey, setActive, apiUp, target,
          apiBase, setApiBase } = useApp();
  const [baseDraft, setBaseDraft] = useState(apiBase);
  const pageOrigin = window.location.origin;
  const crossOrigin = apiBase !== "" && !apiBase.startsWith(pageOrigin);
  const localBackend = /^https?:\/\/(127\.0\.0\.1|localhost)(:|\/|$)/.test(apiBase);
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);

  async function login(e: FormEvent) {
    e.preventDefault();
    if (busy || !password) return;
    const key = "bits_" + username + "_" + password;
    setBusy(true);
    setLoginError(null);
    try {
      const me = await api.withKey(key).whoami();
      if (me.role !== username || me.name !== username) throw new Error();
      keys.forEach(k => removeKey(k.key));
      addKey({key, name: me.name, role: me.role});
      setActive(key);
      go(username === "admin" ? "policy" : "changes");
    } catch {
      setLoginError("Unable to sign in. Check the username, password and API connection.");
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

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
      {config?.auth_enabled && !activeKey && apiBase === DEFAULT_API_BASE && (
        <form className="card stack role-login" onSubmit={login}>
          <h1>Sign in</h1>
          <label htmlFor="username">Username</label>
          <select id="username" autoComplete="username" value={username} disabled={busy}
            onChange={e => {setUsername(e.target.value); setPassword(""); setLoginError(null);}}>
            <option value="admin">admin</option>
            <option value="approver">approver</option>
            <option value="submitter">submitter</option>
          </select>
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" required
            value={password} onChange={e => setPassword(e.target.value)} disabled={busy}/>
          <ErrorNote error={loginError}/>
          <button type="submit" className="primary" disabled={busy || !password}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      )}
      <h1>Connection</h1>
      <div className="grid two">
        <Card title="Backend">
          <form className="row" onSubmit={(e) => { e.preventDefault(); setApiBase(baseDraft); }}>
            <label htmlFor="api-base" className="sr-only">Backend URL</label>
            <input id="api-base" className="grow-input" value={baseDraft} spellCheck={false}
                   placeholder="same origin (served by the backend)"
                   onChange={(e) => setBaseDraft(e.target.value)} />
            <button disabled={busy} type="submit">Connect</button>
          </form>
          {DEFAULT_API_BASE && apiBase !== DEFAULT_API_BASE && (
            <p>
              <button type="button" className="primary"
                      onClick={() => { setBaseDraft(DEFAULT_API_BASE); setApiBase(DEFAULT_API_BASE); }}>
                Use the hosted demo API
              </button>{" "}
              <span className="small muted">{DEFAULT_API_BASE}</span>
            </p>
          )}
          <p className="muted small">Backend URL: {apiBase || "same origin"}. Leave empty when the backend
            serves this page (<code>/console</code>).</p>
          {configError && !localBackend && crossOrigin && (
            <div className="note">
              <p><strong>Cannot reach the API at {apiBase}.</strong> The public demo runs on a free
                plan that sleeps when idle; the first request can take up to a minute. Wait, then
                reload this page.</p>
              <p className="small">To use a backend on your own machine instead, enter
                <code> http://127.0.0.1:8000</code> above and start <code>make console-stack</code>.</p>
            </div>
          )}
          {configError && (localBackend || !crossOrigin) && (
            <div className="note">
              {crossOrigin && (
                <p>
                  <a className="button-link" href={`${apiBase}/console/`}>Open the console from my local backend</a>
                  <span className="small"> Works in every browser (Safari included) once the backend runs.</span>
                </p>
              )}
              <p><strong>Cannot reach the backend.</strong> This console is only the frontend; the
                framework runs on your machine. Start it from the repository root:</p>
              <pre className="log small">{crossOrigin
                ? `CORS_ORIGINS=${pageOrigin} make console-stack`
                : "make console-stack"}</pre>
              {crossOrigin && <p className="small">The backend must allow this page's origin
                (<code>{pageOrigin}</code>); <code>make console-stack</code> already allows
                GitHub Pages and the Vite dev server. Chrome may ask to let this site reach
                devices on your local network: allow it. Safari blocks https pages from calling
                http://127.0.0.1; use Chrome, Firefox or Edge, or open <code>/console</code>
                on the backend instead.</p>}
            </div>
          )}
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
        <Card title="Advanced · API keys">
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
