import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The Python framework is the backend. In development, Vite proxies API calls to it, so the
// browser talks to one origin and no CORS is needed. `npm run build` emits dist/, which the
// backend serves at /console.
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export default defineConfig(({ command }) => ({
  plugins: [react()],
  base: command === "build" ? "/console/" : "/",
  server: {
    port: 5173,
    proxy: {
      "/api": { target: backend, changeOrigin: true },
      "/dashboard": { target: backend, changeOrigin: true },
      "/docs": { target: backend, changeOrigin: true },
      "/openapi.json": { target: backend, changeOrigin: true },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/__tests__/setup.ts"],
  },
}));
