/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Optional absolute API origin; defaults to same-origin /api (proxied in dev). */
  readonly VITE_API_URL?: string;
}
