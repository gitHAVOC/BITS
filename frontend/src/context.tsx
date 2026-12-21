// App-wide state: server config, the in-memory keyring, and status polling.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Api } from "./api";
import type { Config, Role, TargetStatus } from "./types";

export interface StoredKey {
  key: string;
  name: string;
  role: Role;
}

interface AppState {
  api: Api;
  approverApi: Api;
  config: Config | null;
  configError: string | null;
  keys: StoredKey[];
  activeKey: StoredKey | null;
  addKey: (key: StoredKey) => void;
  removeKey: (key: string) => void;
  setActive: (key: string) => void;
  apiUp: boolean | null;
  target: TargetStatus | null;
  refreshStatus: () => void;
  needsKey: boolean;
  apiBase: string;
  setApiBase: (value: string) => void;
}

const BASE_STORAGE_KEY = "bits.apiBase";

/** Same origin when served by the backend (/console); otherwise the build default
 *  (VITE_API_BASE, e.g. http://127.0.0.1:8000 on GitHub Pages) or the user's choice. */
function initialApiBase(): string {
  try {
    const saved = window.localStorage.getItem(BASE_STORAGE_KEY);
    if (saved !== null) return saved;
  } catch {
    /* ignore */
  }
  return (import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");
}

const AppContext = createContext<AppState | null>(null);

export function AppProvider({ children, fetcher }: { children: ReactNode; fetcher?: typeof fetch }) {
  const [keys, setKeys] = useState<StoredKey[]>([]); // memory only: never localStorage
  const [activeKeyValue, setActiveKeyValue] = useState<string | null>(null);
  const [config, setConfig] = useState<Config | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [apiUp, setApiUp] = useState<boolean | null>(null);
  const [target, setTarget] = useState<TargetStatus | null>(null);

  const activeKey = keys.find((k) => k.key === activeKeyValue) ?? null;
  const [apiBase, setApiBaseState] = useState<string>(initialApiBase);
  const setApiBase = (value: string) => {
    const clean = value.trim().replace(/\/+$/, "");
    setApiBaseState(clean);
    try {
      window.localStorage.setItem(BASE_STORAGE_KEY, clean); // a URL, never a key
    } catch {
      /* storage unavailable: keep it in memory */
    }
  };
  const api = useMemo(() => new Api(() => activeKey?.key, fetcher, apiBase),
    [activeKey?.key, fetcher, apiBase]);
  const approverApi = useMemo(() => {
    const approver = keys.find((k) => k.role === "approver") ?? keys.find((k) => k.role === "admin");
    return approver ? api.withKey(approver.key) : api;
  }, [keys, api]);

  useEffect(() => {
    setConfig(null);
    new Api(() => undefined, fetcher, apiBase).config()
      .then((c) => { setConfig(c); setConfigError(null); })
      .catch((e) => setConfigError(e instanceof Error ? e.message : String(e)));
  }, [fetcher, apiBase]);

  const needsKey = Boolean(config?.auth_enabled) && !activeKey;

  const refreshStatus = useCallback(() => {
    api.health().then(() => setApiUp(true)).catch(() => setApiUp(false));
    if (!needsKey) api.target().then(setTarget).catch(() => setTarget(null));
  }, [api, needsKey]);

  useEffect(() => {
    refreshStatus();
    const timer = setInterval(refreshStatus, 5000);
    return () => clearInterval(timer);
  }, [refreshStatus]);

  const value: AppState = {
    api, approverApi, config, configError, keys, activeKey, apiUp, target, refreshStatus, needsKey,
    apiBase, setApiBase,
    addKey: (k) => {
      setKeys((prev) => [...prev.filter((p) => p.key !== k.key), k]);
      setActiveKeyValue((current) => current ?? k.key);
    },
    removeKey: (key) => {
      setKeys((prev) => prev.filter((p) => p.key !== key));
      setActiveKeyValue((current) => (current === key ? null : current));
    },
    setActive: setActiveKeyValue,
  };
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppState {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp outside AppProvider");
  return ctx;
}

/** Minimal hash router: "#/changes/12/deploy" -> ["changes", "12", "deploy"]. */
export function useRoute(): string[] {
  const read = () => (window.location.hash.replace(/^#\/?/, "") || "changes").split("/").filter(Boolean);
  const [route, setRoute] = useState<string[]>(read);
  useEffect(() => {
    const onChange = () => setRoute(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

export function go(path: string): void {
  window.location.hash = path.startsWith("#") ? path : `#/${path.replace(/^\//, "")}`;
}
