// Change Validation dashboard: vanilla JS, no build step, no third-party code.
// The API key lives only in the `state` object below (never localStorage or cookies).
"use strict";

const REFRESH_MS = 10000;
const TIERS = ["LOW", "MEDIUM", "HIGH"];
const EXPERIMENTS = { A: "A: conventional", B: "B: risk-based", C: "C: risk-based + verify/rollback" };
const state = {
  apiKey: null,
  tier: "ALL",
  sort: "id:desc",
  page: 1,
  pageSize: 20,
  openEvidence: new Set(),
  timer: null,
  needsKey: false,
};

const app = document.getElementById("app");

// --- Utilities -----------------------------------------------------------------

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? esc(iso) : d.toLocaleString();
}

function fmt(n, digits = 2) {
  return n === null || n === undefined ? "n/a" : Number(n).toFixed(digits);
}

class AuthError extends Error {}

async function api(path) {
  const headers = { Accept: "application/json" };
  if (state.apiKey) headers["X-API-Key"] = state.apiKey;
  const res = await fetch(path, { headers });
  if (res.status === 401) throw new AuthError("unauthorised");
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) { /* not JSON */ }
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json();
}

const ICONS = {
  good: '<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  bad: '<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
  neutral: '<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 8h8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
};

function status(kind, label) {
  return `<span class="status status-${kind}">${ICONS[kind]}${esc(label)}</span>`;
}

function resultStatus(value) {
  if (value === "PASSED" || value === "SUCCESS" || value === "APPROVED") return status("good", value);
  if (value === "FAILED" || value === "REJECTED" || value === "BLOCKED") return status("bad", value);
  return status("neutral", value || "none");
}

function gateStatus(gate) {
  return gate.allowed ? status("good", "Open") : status("bad", "Closed");
}

function tier(level) {
  return `<span class="tier tier-${esc(level)}">${esc(level)}</span>`;
}

// Horizontal bar chart in inline SVG. rows: [{label, value, color, display}]
function barChart(rows, { title, max, unit = "" } = {}) {
  if (!rows.length) return '<p class="muted">No data yet.</p>';
  const labelW = 156, barW = 196, valueW = 60, rowH = 30, top = 6;
  const width = labelW + barW + valueW;
  const height = top + rows.length * rowH + 6;
  const scaleMax = max || Math.max(...rows.map((r) => r.value), 1);
  const bars = rows.map((r, i) => {
    const y = top + i * rowH;
    const w = Math.max(r.value > 0 ? 2 : 0, (r.value / scaleMax) * barW);
    const shown = r.display ?? `${r.value}${unit}`;
    return `<g>
      <title>${esc(r.label)}: ${esc(shown)}</title>
      <text x="${labelW - 10}" y="${y + 19}" text-anchor="end">${esc(r.label)}</text>
      <rect class="mark" x="${labelW}" y="${y + 6}" width="${w}" height="${rowH - 12}" rx="4" fill="${r.color}"></rect>
      <rect class="hit" x="0" y="${y}" width="${width}" height="${rowH}"></rect>
      <text x="${labelW + w + 8}" y="${y + 19}">${esc(shown)}</text>
    </g>`;
  }).join("");
  return `<svg class="chart" role="img" aria-label="${esc(title || "bar chart")}"
      viewBox="0 0 ${width} ${height}" width="${width}" height="${height}"
      style="max-width:100%;height:auto" preserveAspectRatio="xMinYMin meet">
    <line class="baseline" x1="${labelW}" x2="${labelW}" y1="${top}" y2="${height - 6}"></line>
    ${bars}
  </svg>
  <details><summary>Show as table</summary>
    <table><thead><tr><th>Item</th><th class="num">Value</th></tr></thead><tbody>
    ${rows.map((r) => `<tr><td>${esc(r.label)}</td><td class="num">${esc(r.display ?? r.value + unit)}</td></tr>`).join("")}
    </tbody></table></details>`;
}

const cssVar = (name) => `var(${name})`;

// --- Views -----------------------------------------------------------------------

async function renderQueue() {
  const [sort, order] = state.sort.split(":");
  const params = new URLSearchParams({ page: state.page, page_size: state.pageSize, sort, order });
  if (state.tier !== "ALL") params.set("risk_level", state.tier);
  const data = await api(`/api/changes?${params}`);
  if (state.page > 1 && data.items.length === 0 && data.total > 0) {
    state.page = data.pages;
    return renderQueue();
  }
  const filters = ["ALL", ...TIERS].map((t) => (
    `<button type="button" data-tier="${t}" aria-pressed="${state.tier === t}">${t === "ALL" ? "All tiers" : t}</button>`
  )).join("");
  const rows = data.items.map((c) => `<tr>
      <td class="num hide-narrow">${c.id}</td>
      <td><a href="#/change/${c.id}">${esc(c.title)}</a></td>
      <td>${tier(c.risk_level)}</td>
      <td class="num">${fmt(c.risk_score)}</td>
      <td>${gateStatus(c.gate)}</td>
      <td class="hide-narrow">${when(c.created_at)}</td>
    </tr>`).join("");
  app.innerHTML = `
    <h1>Change queue</h1>
    <p class="muted">${data.total} change${data.total === 1 ? "" : "s"}${state.tier === "ALL" ? "" : ` in ${state.tier}`}.
      Gate: every required check has a latest PASSED result, and HIGH changes are approved.</p>
    <div class="toolbar">
      <div class="segmented" role="group" aria-label="Filter by tier">${filters}</div>
      <label>Sort
        <select id="sort">
          <option value="id:desc">Newest first</option>
          <option value="id:asc">Oldest first</option>
          <option value="risk_score:desc">Highest score</option>
          <option value="risk_score:asc">Lowest score</option>
          <option value="title:asc">Title A to Z</option>
        </select>
      </label>
    </div>
    <div class="card table-wrap">
      ${data.items.length ? `<table>
        <caption class="muted" style="text-align:left;caption-side:top;padding-bottom:6px">Registered changes</caption>
        <thead><tr><th class="num hide-narrow" scope="col">ID</th><th scope="col">Title</th><th scope="col">Tier</th>
          <th class="num" scope="col">Score</th><th scope="col">Gate</th><th class="hide-narrow" scope="col">Created</th></tr></thead>
        <tbody>${rows}</tbody></table>` : '<p class="muted">No changes match.</p>'}
    </div>
    <div class="pager">
      <button type="button" id="prev" ${state.page <= 1 ? "disabled" : ""}>Previous</button>
      <span>Page ${data.page} of ${Math.max(1, data.pages)}</span>
      <button type="button" id="next" ${state.page >= data.pages ? "disabled" : ""}>Next</button>
    </div>`;
  document.getElementById("sort").value = state.sort;
  document.getElementById("sort").addEventListener("change", (e) => { state.sort = e.target.value; state.page = 1; refresh(); });
  app.querySelectorAll("[data-tier]").forEach((b) => b.addEventListener("click", () => {
    state.tier = b.dataset.tier; state.page = 1; refresh();
  }));
  document.getElementById("prev").addEventListener("click", () => { state.page -= 1; refresh(); });
  document.getElementById("next").addEventListener("click", () => { state.page += 1; refresh(); });
}

async function renderChange(id) {
  const base = `/api/changes/${encodeURIComponent(id)}`;
  const [change, breakdown, gate, validations, approvals, pipelines, audit] = await Promise.all([
    api(base), api(`${base}/breakdown`), api(`${base}/gate`), api(`${base}/validation-runs`),
    api(`${base}/approvals`), api(`${base}/pipeline-runs`), api(`${base}/audit`),
  ]);
  const latest = {};
  validations.forEach((v) => { if (!v.invalidated_at && !latest[v.check_name]) latest[v.check_name] = v; });
  const contributions = Object.entries(breakdown.contributions).map(([name, value]) => ({
    label: `${name} (${breakdown.factors[name]} x ${breakdown.weights[name]})`,
    value, color: cssVar("--bar"), display: fmt(value),
  }));
  const checks = gate.required.map((check) => {
    const v = latest[check];
    const evidence = v && v.evidence ? `<details data-evidence="${v.id}" ${state.openEvidence.has(v.id) ? "open" : ""}>
        <summary>Evidence</summary><pre>${esc(v.evidence)}</pre></details>` : "";
    const approvalNote = check === "manual_approval" ? '<div class="muted">Decided by the approval gate</div>' : "";
    return `<tr><td><code>${esc(check)}</code>${approvalNote}</td>
      <td>${v ? resultStatus(v.status) : status("neutral", "not run")}</td>
      <td class="num">${v && v.duration_ms !== null && v.duration_ms !== undefined ? `${v.duration_ms} ms` : ""}</td>
      <td class="hide-narrow">${v ? esc(v.mode || "") : ""}</td>
      <td>${evidence}</td></tr>`;
  }).join("");
  const approvalItems = approvals.map((a) => `<li>${resultStatus(a.decision)} by <strong>${esc(a.approver)}</strong>
      ${a.on_behalf_of ? `(for ${esc(a.on_behalf_of)})` : ""} <span class="when">${when(a.created_at)}</span>
      ${a.invalidated_at ? '<span class="muted">(invalidated by reassessment)</span>' : ""}
      ${a.justification ? `<div>${esc(a.justification)}</div>` : ""}</li>`).join("");
  const pipelineItems = pipelines.map((p) => `<li>
      <div class="when">${when(p.created_at)}${p.duration_ms ? ` · ${(p.duration_ms / 1000).toFixed(1)} s` : ""}</div>
      Build ${resultStatus(p.build_status)} · Approval ${resultStatus(p.approval_status)} ·
      Deploy ${resultStatus(p.deployment_status)} · Verify ${resultStatus(p.verification_status)} ·
      Rollback ${resultStatus(p.rollback_status)}
      ${p.details ? `<div class="muted">${esc(p.details)}</div>` : ""}</li>`).join("");
  const auditRows = audit.map((e) => `<tr><td>${when(e.created_at)}</td><td><code>${esc(e.event)}</code></td>
      <td>${esc(e.actor || "")}</td><td class="hide-narrow">${esc(e.details || "")}</td></tr>`).join("");

  app.innerHTML = `
    <p><a href="#/">&larr; Change queue</a></p>
    <h1>${esc(change.title)}</h1>
    <p class="muted">Change ${change.id} · ${tier(change.risk_level)} · score ${fmt(change.risk_score)} · created ${when(change.created_at)}</p>
    <p>${esc(change.description)}</p>
    <div class="grid two">
      <section class="card" aria-labelledby="h-gate">
        <h2 id="h-gate">Deployment gate</h2>
        <p>${gateStatus(gate)}</p>
        ${gate.reasons.length ? `<ul class="reasons">${gate.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : '<p class="muted">All requirements met.</p>'}
      </section>
      <section class="card" aria-labelledby="h-factors">
        <h2 id="h-factors">Risk factor contributions</h2>
        ${barChart(contributions, { title: "Weighted contribution of each factor", max: 35 })}
        <p class="muted">Sum ${fmt(breakdown.risk_score)}; HIGH at ${breakdown.thresholds.HIGH}, MEDIUM at ${breakdown.thresholds.MEDIUM}.</p>
      </section>
    </div>
    <section class="card" style="margin-top:16px" aria-labelledby="h-checks">
      <h2 id="h-checks">Required checks and latest results</h2>
      <div class="table-wrap"><table><thead><tr><th scope="col">Check</th><th scope="col">Latest</th>
        <th class="num" scope="col">Duration</th><th class="hide-narrow" scope="col">Mode</th><th scope="col">Evidence</th></tr></thead>
        <tbody>${checks}</tbody></table></div>
    </section>
    <div class="grid two" style="margin-top:16px">
      <section class="card" aria-labelledby="h-approvals">
        <h2 id="h-approvals">Approvals</h2>
        ${approvals.length ? `<ul class="timeline">${approvalItems}</ul>` : '<p class="muted">None recorded.</p>'}
      </section>
      <section class="card" aria-labelledby="h-pipelines">
        <h2 id="h-pipelines">Pipeline runs</h2>
        ${pipelines.length ? `<ul class="timeline">${pipelineItems}</ul>` : '<p class="muted">None recorded.</p>'}
      </section>
    </div>
    <section class="card" style="margin-top:16px" aria-labelledby="h-audit">
      <h2 id="h-audit">Audit trail</h2>
      <div class="table-wrap"><table><thead><tr><th scope="col">When</th><th scope="col">Event</th>
        <th scope="col">Actor</th><th class="hide-narrow" scope="col">Details</th></tr></thead><tbody>${auditRows}</tbody></table></div>
    </section>`;
  app.querySelectorAll("details[data-evidence]").forEach((d) => d.addEventListener("toggle", () => {
    const vid = Number(d.dataset.evidence);
    if (d.open) state.openEvidence.add(vid); else state.openEvidence.delete(vid);
  }));
}

async function renderOverview() {
  const [summary, experiments] = await Promise.all([api("/api/reports/summary"), api("/api/reports/experiments")]);
  const dist = TIERS.map((t) => ({ label: t, value: summary.risk_distribution[t] || 0, color: cssVar(`--tier-${t.toLowerCase()}`) }));
  const statusColor = { PASSED: "--good", SUCCESS: "--good", FAILED: "--critical", SKIPPED: "--axis", NOT_STARTED: "--axis" };
  const toRows = (obj) => Object.entries(obj).map(([k, v]) => ({
    label: k, value: v, color: cssVar(statusColor[k] || "--axis"),
  }));
  const validationRows = toRows(summary.validation_results);
  const totalValidations = validationRows.reduce((s, r) => s + r.value, 0);
  const passRate = totalValidations ? (100 * (summary.validation_results.PASSED || 0)) / totalValidations : null;
  const rollbacks = Object.values(summary.rollback_results || {}).reduce((s, v) => s + v, 0);
  const expEntries = Object.entries(experiments.experiments || {});
  const expRows = expEntries.map(([e, d], i) => ({
    label: `Experiment ${e}`, name: EXPERIMENTS[e] || e, value: d.overall.avg_validation_s || 0,
    color: cssVar(`--series-${i + 1}`), display: `${fmt(d.overall.avg_validation_s)} s`,
  }));
  app.innerHTML = `
    <h1>Overview</h1>
    <div class="grid tiles" style="margin:16px 0">
      <div class="card tile"><div class="value">${summary.total_changes}</div><div class="label">Changes registered</div></div>
      <div class="card tile"><div class="value">${passRate === null ? "n/a" : `${passRate.toFixed(1)}%`}</div><div class="label">Validation results PASSED</div></div>
      <div class="card tile"><div class="value">${rollbacks}</div><div class="label">Rollbacks recorded</div></div>
      <div class="card tile"><div class="value">${experiments.total_runs}</div><div class="label">Experiment runs</div></div>
    </div>
    <div class="grid two">
      <section class="card" aria-labelledby="h-dist"><h2 id="h-dist">Risk distribution</h2>
        ${barChart(dist, { title: "Changes per risk tier" })}</section>
      <section class="card" aria-labelledby="h-val"><h2 id="h-val">Validation results</h2>
        ${barChart(validationRows, { title: "Validation results by status" })}</section>
      <section class="card" aria-labelledby="h-ver"><h2 id="h-ver">Deployment verification</h2>
        ${barChart(toRows(summary.deployment_verification), { title: "Pipeline verification status" })}
        <p class="muted">Rollbacks: ${Object.entries(summary.rollback_results || {}).map(([k, v]) => `${esc(k)} ${v}`).join(", ") || "none"}</p></section>
      <section class="card" aria-labelledby="h-exp"><h2 id="h-exp">Validation time per experiment</h2>
        ${expRows.length ? `<div class="legend">${expRows.map((r) => `<span><i style="background:${r.color}"></i>${esc(r.name)}</span>`).join("")}</div>
          ${barChart(expRows, { title: "Average validation time per experiment" })}` : '<p class="muted">No experiment data yet. Run <code>make benchmark</code>.</p>'}</section>
    </div>
    ${Object.keys(summary.avg_validation_ms_by_tier || {}).length ? `
    <section class="card" style="margin-top:16px" aria-labelledby="h-avg"><h2 id="h-avg">Average validation per tier (runner invocations)</h2>
      <div class="table-wrap"><table><thead><tr><th scope="col">Tier</th><th class="num" scope="col">Runs</th><th class="num" scope="col">Avg time (s)</th><th class="num" scope="col">Avg checks</th></tr></thead><tbody>
      ${TIERS.filter((t) => summary.validation_runs_by_tier[t]).map((t) => `<tr><td>${tier(t)}</td><td class="num">${summary.validation_runs_by_tier[t]}</td>
        <td class="num">${fmt(summary.avg_validation_ms_by_tier[t] / 1000)}</td><td class="num">${fmt(summary.avg_checks_executed_by_tier[t])}</td></tr>`).join("")}
      </tbody></table></div></section>` : ""}`;
}

// --- Routing, refresh, auth ---------------------------------------------------------

function route() {
  const hash = location.hash || "#/";
  const match = hash.match(/^#\/change\/(\d+)$/);
  if (match) return { name: "change", id: match[1] };
  if (hash === "#/overview") return { name: "overview" };
  return { name: "queue" };
}

function markNav(name) {
  document.querySelectorAll("nav a").forEach((a) => {
    const active = a.dataset.route === name || (name === "change" && a.dataset.route === "queue");
    if (active) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
}

function showAuth(message) {
  state.needsKey = true;
  document.getElementById("auth").hidden = false;
  app.hidden = true;
  document.getElementById("auth-error").textContent = message || "";
  document.getElementById("key").focus();
}

// Re-rendering replaces the DOM, so remember which control had focus and restore it
// (otherwise the 10-second refresh would throw keyboard users back to the top).
function focusKey(el) {
  if (!el || !app.contains(el)) return null;
  if (el.id) return `#${el.id}`;
  if (el.dataset.tier) return `[data-tier="${el.dataset.tier}"]`;
  if (el.closest("details[data-evidence]")) {
    return `details[data-evidence="${el.closest("details").dataset.evidence}"] summary`;
  }
  if (el.getAttribute("href")) return `a[href="${el.getAttribute("href")}"]`;
  return null;
}

async function refresh() {
  if (state.needsKey) return;
  const r = route();
  markNav(r.name);
  const focused = focusKey(document.activeElement);
  app.setAttribute("aria-busy", "true");
  try {
    if (r.name === "change") await renderChange(r.id);
    else if (r.name === "overview") await renderOverview();
    else await renderQueue();
    if (focused) {
      const target = app.querySelector(focused);
      if (target) target.focus();
    }
    document.getElementById("updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (err) {
    if (err instanceof AuthError) {
      showAuth(state.apiKey ? "That key was rejected (invalid or revoked)." : "");
      state.apiKey = null;
    } else {
      app.innerHTML = `<div class="card"><h1>Could not load</h1><p class="error">${esc(err.message)}</p></div>`;
    }
  } finally {
    app.setAttribute("aria-busy", "false");
  }
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
}

document.getElementById("theme").addEventListener("click", () => {
  const current = document.documentElement.dataset.theme
    || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  setTheme(current === "dark" ? "light" : "dark");
});
document.getElementById("refresh").addEventListener("click", refresh);
document.getElementById("signout").addEventListener("click", () => {
  state.apiKey = null;
  document.getElementById("signout").hidden = true;
  showAuth("Key forgotten.");
});
document.getElementById("auth-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = document.getElementById("key");
  state.apiKey = input.value.trim();
  input.value = "";
  state.needsKey = false;
  document.getElementById("auth").hidden = true;
  document.getElementById("signout").hidden = false;
  app.hidden = false;
  refresh();
});
window.addEventListener("hashchange", () => { state.openEvidence.clear(); refresh(); app.focus(); });

refresh();
state.timer = setInterval(refresh, REFRESH_MS);
