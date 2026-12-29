import { useEffect } from "react";
import { LoginPage } from "./pages/Login";
import { DEFAULT_API_BASE, go, usePermissions, useApp, useRoute } from "./context";
import { Status } from "./components/ui";
import { ChangesPage, NewChangePage } from "./pages/Changes";
import { ChangeWorkspace } from "./pages/ChangeWorkspace";
import { ConnectionPage } from "./pages/Connection";
import { ScenariosPage } from "./pages/Scenarios";
import { TargetPage } from "./pages/Target";

import { PolicyPage } from "./pages/Policy";
import { Insights } from "./pages/Insights";

const TOOLS = [
  ["dashboard", "Target & jobs"],
  ["policy", "Risk & rules"],
  ["insights", "Pipelines & evaluation"],
  ["scenarios", "Scenarios"],
  ["connection", "Connection"],
] as const;

export function App() {
  const route = useRoute();
  const { needsKey, config, configError, apiUp, activeKey, target, api, keys, removeKey, apiBase } = useApp();
  const {admin, register} = usePermissions();
  const path = route[0] === "target" ? "dashboard" : route.join("/");
  const dashboard = TOOLS.some(([href]) => href === path) || needsKey || !!configError;

  const signedOut = Boolean(DEFAULT_API_BASE) && apiBase === DEFAULT_API_BASE && !activeKey;
  const restricted = !!activeKey && !admin &&
    (dashboard || (route[0] === "changes" && route[1] === "new" && !register));
  useEffect(() => {
    if (signedOut) {
      if (path !== "login") window.location.replace("#/login");
    } else if (restricted) {
      if (!configError) window.location.replace("#/changes");
    } else if ((needsKey || configError) && path !== "connection") {
      go("connection");
    } else if (path === "login") {
      go("changes");
    }
  }, [restricted, signedOut, needsKey, configError, path]);

  if (signedOut) return <LoginPage />;
  if (restricted && configError) return <main role="alert">Connection unavailable. Reload to reconnect.</main>;
  if (restricted || path === "login") return null;

  let page;
  if (route[0] === "connection") page = <ConnectionPage />;
  else if (needsKey || configError) page = <ConnectionPage />;
  else if (route[0] === "changes" && route[1] === "new") page = <NewChangePage />;
  else if (route[0] === "changes" && route[1] && /^\d+$/.test(route[1]))
    page = <ChangeWorkspace key={route[1] + activeKey?.name} id={Number(route[1])} tab={route[2] ?? "overview"} />;
  else if (route[0] === "scenarios") page = <ScenariosPage />;
  else if (path === "policy") page = <PolicyPage />;
  else if (path === "insights") page = <Insights />;
  else if (path === "dashboard") page = <TargetPage />;
  else page = <ChangesPage />;

  return (
    <>
      <a className="skip-link" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        Skip to content
      </a>
      <header className="topbar">
        <div className="brand"><img className="bits-emblem" src={import.meta.env.BASE_URL + "bits-pilani.png"} alt="BITS Pilani" /><span>Design and Development of a Risk-Based Automated Framework for Software Change Validation and Deployment Verification</span></div>
        <nav aria-label="Main">
          <a href="#/changes" aria-current={!dashboard ? "page" : undefined}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1"/></svg>Changes</a>
          {admin && <a href="#/dashboard" aria-current={dashboard ? "page" : undefined}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3h7v10H3zM14 3h7v6h-7zM3 17h7v4H3zM14 13h7v8h-7z"/></svg>Dashboard</a>}
        </nav>
        {activeKey ? <button type="button" onClick={() => keys.forEach(k => removeKey(k.key))}>
          Sign out · {activeKey.role}
        </button> : <span className="workspace-name">BITS</span>}</header>
      <main id="main" tabIndex={-1} className="stack">
        {!dashboard && (
          <nav className="tabs" aria-label="Changes">
            <a href="#/changes" aria-current={path !== "changes/new" ? "page" : undefined}>Change list</a>
            {register && <a href="#/changes/new" aria-current={path === "changes/new" ? "page" : undefined}>Register</a>}
          </nav>
        )}
        {dashboard && (
          <>
            <nav className="tabs" aria-label="Dashboard tools">
              {TOOLS.map(([href, label]) => (
                <a key={href} href={`#/${href}`} aria-current={path === href ? "page" : undefined}>{label}</a>
              ))}
              <a href={api.url("/dashboard/")} target="_blank" rel="noreferrer">Reports ↗</a>
              <a href={api.url("/docs")} target="_blank" rel="noreferrer">API docs ↗</a>
            </nav>
            <div className="pills" aria-label="Connection status">
              {apiUp === false ? <Status kind="bad">API down</Status> : <Status kind={apiUp ? "good" : "busy"}>API</Status>}
              {config && (config.auth_enabled
                ? <Status kind={activeKey ? "good" : "bad"}>{activeKey ? `${activeKey.name} (${activeKey.role})` : "no key"}</Status>
                : <Status kind="neutral">auth off</Status>)}
              {config && <Status kind={config.jobs_enabled ? "good" : "neutral"}>jobs {config.jobs_enabled ? "on" : "off"}</Status>}
              {target && <Status kind={target.reachable && target.status === "UP" ? "good" : "bad"}>
                target {target.reachable ? `${target.status ?? "?"} ${target.version ?? ""}` : "down"}</Status>}
            </div>
          </>
        )}
        {page}
      </main>
    </>
  );
}
