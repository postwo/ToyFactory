/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_OLLAMA_HOST: string;
  readonly VITE_OLLAMA_MODEL: string;
  readonly VITE_OLLAMA_NUM_CTX: string;
  readonly VITE_OLLAMA_TIMEOUT_MS: string;
  readonly VITE_OLLAMA_RETRIES: string;
  readonly VITE_BRIDGE_HOST: string;
  readonly VITE_BRIDGE_TIMEOUT_MS: string;
  readonly VITE_PROBE_TIMEOUT_MS: string;
  readonly VITE_DEMO_MODE: string;
  readonly VITE_ESCALATION_DAILY_LIMIT: string;
  readonly VITE_ESCALATION_MIN_CONFIDENCE: string;
  readonly VITE_FONT_ORIGIN: string;
  readonly VITE_FONT_STATIC_ORIGIN: string;
  readonly VITE_FONT_STYLESHEET_URL: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
