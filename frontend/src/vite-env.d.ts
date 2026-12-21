/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Backend base URL baked in at build time ("" = same origin, e.g. served at /console). */
  readonly VITE_API_BASE?: string;
}
