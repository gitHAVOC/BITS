import { useEffect } from "react";
import { go, useApp, useRoute } from "./context";
import { Status } from "./components/ui";
import { ChangesPage, NewChangePage } from "./pages/Changes";
import { ChangeWorkspace } from "./pages/ChangeWorkspace";
import { ConnectionPage } from "./pages/Connection";
import { ScenariosPage } from "./pages/Scenarios";
import { TargetPage } from "./pages/Target";

const NAV = [
  ["changes", "Changes"],
  ["changes/new", "Register"],
  ["scenarios", "Scenarios"],
  ["target", "Target & jobs"],
] as const;
// The backend URL is chosen automatically (VITE_API_BASE). The Connection page is not in the
// navigation; it opens by itself only when the API cannot be reached or a key is needed.

export function App() {
  const route = useRoute();
  const { needsKey, config, configError, apiUp, activeKey, target, api } = useApp();
  const path = route.join("/");

  useEffect(() => {
    if ((needsKey || configError) && route[0] !== "connection") go("connection");
  }, [needsKey, configError, route]);

  let page;
  if (route[0] === "connection") page = <ConnectionPage />;
  else if (needsKey || configError) page = <ConnectionPage />;
  else if (route[0] === "changes" && route[1] === "new") page = <NewChangePage />;
  else if (route[0] === "changes" && route[1] && /^\d+$/.test(route[1]))
    page = <ChangeWorkspace id={Number(route[1])} tab={route[2] ?? "overview"} />;
  else if (route[0] === "scenarios") page = <ScenariosPage />;
  else if (route[0] === "target") page = <TargetPage />;
  else page = <ChangesPage />;

  const current = NAV.slice().reverse().find(([p]) => path === p || path.startsWith(`${p}/`))?.[0]
    ?? (route[0] === "changes" ? "changes" : "");

  return (
    <>
      <a className="skip-link" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        Skip to content
      </a>
      <header className="topbar">
        <div className="brand"><span className="brand-mark" aria-hidden="true" />Change Validation Test Console</div>
        <nav aria-label="Main">
          {NAV.map(([p, label]) => (
            <a key={p} href={`#/${p}`} aria-current={current === p ? "page" : undefined}>{label}</a>
          ))}
          <a href={api.url("/dashboard/")} target="_blank" rel="noreferrer">Dashboard</a>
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
      </header>
      <main id="main" tabIndex={-1}>{page}</main>
      <footer className="footer">
        Frontend for the Risk-Based Change Validation Framework (backend: FastAPI). <a href={api.url("/docs")} target="_blank" rel="noreferrer">API docs</a>
      </footer>
    </>
  );
}
