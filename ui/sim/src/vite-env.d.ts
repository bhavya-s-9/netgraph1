/// <reference types="vite/client" />

// Vite-defined env keys for the Sim Console. Only inter-service-key auth for
// the internal-truth WS is read at runtime; add more here as they appear.
interface ImportMetaEnv {
  readonly VITE_INTER_SERVICE_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
