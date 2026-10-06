// All build-time configuration. Read here once; nothing else touches import.meta.env.

const env = import.meta.env;

export const config = {
  /** "mock" runs an in-browser fake backend on static data; "http" talks to the real one. */
  apiMode: (env.VITE_API_MODE ?? "mock") as "mock" | "http",
  /** Backend base URL, injected rather than hardcoded (handoff invariant 7). */
  apiBaseUrl: env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000",
  /** Debug feature: show the raw masked reply under assistant messages. */
  showMaskedReplies: env.VITE_SHOW_MASKED_REPLIES === "true",
  /** Mock only: delay between streamed tokens. */
  mockDelayMs: Number(env.VITE_MOCK_DELAY_MS ?? 30),
};
