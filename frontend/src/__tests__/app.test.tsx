import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { AppProvider } from "../context";
import { CONFIG, fakeFetch, preview } from "./fakeServer";

function renderApp(fetcher: typeof fetch, hash = "#/changes") {
  window.location.hash = hash;
  return render(<AppProvider fetcher={fetcher}><App /></AppProvider>);
}

const TARGET = { url: "u", reachable: true, status: "UP", version: "v1", deployed_version: "v1", http_status: 200, history: [] };

describe("App", () => {
  it("asks for a key when the server has authentication on, and keeps it in memory", async () => {
    const user = userEvent.setup();
    const fetcher = fakeFetch({
      "GET /api/config": () => ({ body: { ...CONFIG, auth_enabled: true } }),
      "GET /api/health": () => ({ body: { status: "UP" } }),
      "GET /api/whoami": (_u, init) => ((init.headers as Record<string, string>)["X-API-Key"] === "bits_good_key"
        ? { body: { name: "alice", role: "admin", key_id: "good", auth_enabled: true } }
        : { status: 401, body: { detail: "Invalid or revoked API key" } }),
      "GET /api/target": () => ({ body: TARGET }),
    });
    renderApp(fetcher);
    expect(await screen.findByRole("heading", { name: "Connection" })).toBeInTheDocument();
    await user.type(screen.getByLabelText("API key"), "bits_bad_key");
    await user.click(screen.getByRole("button", { name: "Add key" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Key rejected: 401: Invalid or revoked API key");
    await user.clear(screen.getByLabelText("API key"));
    await user.type(screen.getByLabelText("API key"), "bits_good_key");
    await user.click(screen.getByRole("button", { name: "Add key" }));
    expect(await screen.findByText("alice (admin)")).toBeInTheDocument();
    expect(window.localStorage.length).toBe(0);
  });

  it("shows the backend's live risk preview while registering a change", async () => {
    const user = userEvent.setup();
    const fetcher = fakeFetch({
      "GET /api/config": () => ({ body: CONFIG }),
      "GET /api/health": () => ({ body: { status: "UP" } }),
      "GET /api/target": () => ({ body: TARGET }),
      "GET /api/risk/preview": (url) => {
        const n = (k: string) => Number(url.searchParams.get(k));
        return { body: preview(n("impact"), n("complexity"), n("criticality"), n("history")) };
      },
    });
    renderApp(fetcher, "#/changes/new");
    expect(await screen.findByText("52.00")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Boundary 70.00" }));
    await waitFor(() => expect(screen.getByText("70.00")).toBeInTheDocument());
    expect(screen.getAllByText("HIGH").length).toBeGreaterThan(0);
  });

  it("lists changes with tier and gate status", async () => {
    const fetcher = fakeFetch({
      "GET /api/config": () => ({ body: CONFIG }),
      "GET /api/health": () => ({ body: { status: "UP" } }),
      "GET /api/target": () => ({ body: TARGET }),
      "GET /api/changes": () => ({ body: { page: 1, page_size: 15, total: 1, pages: 1, items: [
        { id: 4, title: "Rotate certificates", risk_score: 93, risk_level: "HIGH", created_at: "2026-12-21T10:00:00Z",
          impact: 95, complexity: 90, criticality: 95, history: 90, description: "d", gate: { allowed: false, reasons: [] } }] } }),
    });
    renderApp(fetcher);
    expect(await screen.findByRole("link", { name: "Rotate certificates" })).toHaveAttribute("href", "#/changes/4");
    expect(screen.getByText("Closed")).toBeInTheDocument();
    const main = screen.getByRole("navigation", { name: "Main" });
    expect(Array.from(main.querySelectorAll("a"), a => a.textContent)).toEqual(["Changes", "Dashboard"]);
    expect(screen.queryByText("auth off")).toBeNull();
    await userEvent.click(screen.getByRole("link", { name: "Dashboard" }));
    expect(await screen.findByRole("heading", { name: "Deployment target" })).toBeInTheDocument();
    expect(screen.getByText("auth off")).toBeInTheDocument();
    for (const name of ["Register", "Scenarios", "Target & jobs", "Connection"]) {
      expect(screen.getByRole("link", { name })).toBeInTheDocument();
    }
  });
});
