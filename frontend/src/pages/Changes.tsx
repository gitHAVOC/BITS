import { useCallback, useEffect, useState, type FormEvent } from "react";
import { errorText } from "../api";
import { go, usePermissions, useApp } from "../context";
import { Card, ErrorNote, Status, TierBadge, when } from "../components/ui";
import { FactorInputs, PRESETS, PreviewPanel, usePreview } from "../components/RiskForm";
import type { ChangePage, Factors } from "../types";

export function ChangesPage() {
  const { register } = usePermissions();
  const { api } = useApp();
  const [tier, setTier] = useState("ALL");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<ChangePage | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const params: Record<string, string | number> = { page, page_size: 15 };
    if (tier !== "ALL") params.risk_level = tier;
    api.changes(params).then((d) => { setData(d); setError(null); }).catch((e) => setError(errorText(e)));
  }, [api, page, tier]);
  useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, [load]);

  return (
    <div className="stack">
      <div className="list-bar"><h1>Changes {data && <span className="record-count">{data.total}</span>}</h1>
      <div className="segmented" role="group" aria-label="Filter by tier">
        {["ALL", "LOW", "MEDIUM", "HIGH"].map((t) => (
          <button key={t} type="button" aria-pressed={tier === t} onClick={() => { setTier(t); setPage(1); }}>
            {t === "ALL" ? "All tiers" : t}
          </button>
        ))}
      </div></div>
      <ErrorNote error={error} />
      <Card>
        {data && data.items.length === 0 && <div className="empty-list">
            <svg aria-hidden="true" viewBox="0 0 96 80" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <circle cx="48" cy="40" r="38" fill="currentColor" opacity=".08" stroke="none"/>
              <rect x="27" y="14" width="42" height="52" rx="5" fill="var(--surface)"/>
              <rect x="39" y="10" width="18" height="9" rx="3" fill="var(--surface)"/>
              <path d="M36 30h24M36 39h18M36 48h11"/>
              <circle cx="67" cy="56" r="14" fill="#86edbd"/><path d="m60 56 5 5 9-10" stroke="#103b37"/>
            </svg>
            <h2>{tier === "ALL" ? "No changes yet" : "No matching changes"}</h2>
            <p className="muted">{tier === "ALL" ? (register ? "Register a change to review its risk and required checks." : "Submitted changes will appear here for review.") : "Choose another risk tier to see more records."}</p>
            {register && tier === "ALL" && <a href="#/changes/new">Register a change →</a>}
          </div>}
        {data && data.items.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th scope="col" className="num">ID</th><th scope="col">Title</th><th scope="col">Tier</th>
                  <th scope="col" className="num">Score</th><th scope="col">Gate</th><th scope="col" className="hide-narrow">Created</th></tr>
              </thead>
              <tbody>
                {data.items.map((c) => (
                  <tr key={c.id}>
                    <td className="num">{c.id}</td>
                    <td><a href={`#/changes/${c.id}`}>{c.title}</a></td>
                    <td><TierBadge level={c.risk_level} /></td>
                    <td className="num">{c.risk_score.toFixed(2)}</td>
                    <td>{c.gate?.allowed ? <Status kind="good">Open</Status> : <Status kind="bad">Closed</Status>}</td>
                    <td className="hide-narrow">{when(c.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.pages > 1 && (
          <div className="pager">
            <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
            <span>Page {data.page} of {data.pages}</span>
            <button type="button" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        )}
      </Card>
    </div>
  );
}

export function NewChangePage() {
  const { api, config } = useApp();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [factors, setFactors] = useState<Factors>(PRESETS[1].factors);
  const [change_type, setKind] = useState("General");
  const [environment, setEnvironment] = useState("Staging");
  const [component, setComponent] = useState("Application");
  const { preview, error: previewError } = usePreview(factors, change_type);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const created = await api.createChange({ title, description, change_type, environment, component, ...factors });
      go(`changes/${created.change_id}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <h1>Register a change</h1>
      <div className="grid two">
        <Card title="Change">
          <form onSubmit={submit} className="stack">
            <label htmlFor="title">Title <span className="muted">(3 to 150 characters)</span></label>
            <input id="title" required minLength={3} maxLength={150} value={title}
                   onChange={(e) => setTitle(e.target.value)} placeholder="Modify payment validation" />
            <label htmlFor="description">Description <span className="muted">(at least 5 characters)</span></label>
            <textarea id="description" required minLength={5} maxLength={5000} rows={3} value={description}
                      onChange={(e) => setDescription(e.target.value)} />
            <div className="presets" role="group" aria-label="Factor presets">
              {PRESETS.map((p) => (
                <button key={p.label} type="button" className="chip" onClick={() => setFactors(p.factors)}>{p.label}</button>
              ))}
            </div>
            {config?.version.startsWith("1.")?<p className="note">Connected to v1. Change type, environment and component require the v2 API.</p>:<div className="fields">
              <label>Change type<select value={change_type} onChange={e=>setKind(e.target.value)}>
                {["General","Feature","Bug fix","Configuration","Database","Dependency","Security"].map(k=><option key={k}>{k}</option>)}
              </select></label>
              <label>Target environment<select value={environment} onChange={e=>setEnvironment(e.target.value)}>
                {["Development","Testing","Staging"].map(k=><option key={k}>{k}</option>)}
              </select></label>
              <label>Affected component<input required maxLength={80} value={component} onChange={e=>setComponent(e.target.value)} /></label>
            </div>}
            <FactorInputs factors={factors} onChange={setFactors} />
            <ErrorNote error={error} />
            <button type="submit" className="primary" disabled={busy||!config}>Register change</button>
          </form>
        </Card>
        <Card title="Live risk assessment">
          <p className="muted">Computed by the framework's own engine; nothing is saved until you register.</p>
          <PreviewPanel preview={preview} error={previewError} />
        </Card>
      </div>
    </div>
  );
}
