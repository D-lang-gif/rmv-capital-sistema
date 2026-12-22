/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_RMV_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
