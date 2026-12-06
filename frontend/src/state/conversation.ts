// Render cache for one conversation. The backend is authoritative: this is
// seeded from GET /conversations/{id}, extended by the event stream while a
// turn runs, and replaced wholesale by the next hydrate.

import type { ConversationView, Event, TurnView } from "@/api";

export type TurnStatus = "streaming" | "done" | "error";

/** A TurnView plus what only exists while (or because) it streamed. `masked`
 * fields are "" until the backend reports them. */
export interface CachedTurn extends TurnView {
  status: TurnStatus;
  /** Latest `status` event, e.g. "Masking…". Cleared when tokens arrive. */
  statusMessage?: string;
  error?: string;
}

export interface ConversationCache {
  view: Omit<ConversationView, "turns"> | null;
  turns: CachedTurn[];
}

export type Action =
  | { kind: "hydrate"; view: ConversationView }
  | { kind: "userSent"; tempId: string; text: string }
  | { kind: "event"; event: Event }
  /** The stream itself failed (network, exception) rather than sending `error`. */
  | { kind: "streamFailed"; message: string };

export const emptyCache: ConversationCache = { view: null, turns: [] };

export function isStreaming(cache: ConversationCache): boolean {
  return cache.turns.at(-1)?.status === "streaming";
}

export function conversationReducer(cache: ConversationCache, action: Action): ConversationCache {
  switch (action.kind) {
    case "hydrate": {
      const { turns, ...rest } = action.view;
      return { view: rest, turns: turns.map((t) => ({ ...t, status: "done" })) };
    }
    case "userSent":
      return {
        ...cache,
        turns: [
          ...cache.turns,
          {
            id: action.tempId,
            user: { role: "user", clear: action.text, masked: "" },
            assistant: { role: "assistant", clear: "", masked: "" },
            findings: [],
            unrestored: [],
            kept_clear: [],
            risk_unavailable: false,
            decision_unavailable: false,
            status: "streaming",
          },
        ],
      };
    case "streamFailed":
      return updateStreamingTurn(cache, (t) => ({ ...t, status: "error", error: action.message, statusMessage: undefined }));
    case "event":
      return updateStreamingTurn(cache, (t) => applyEvent(t, action.event));
  }
}

function applyEvent(turn: CachedTurn, event: Event): CachedTurn {
  switch (event.type) {
    case "masked":
      return { ...turn, id: event.turn_id, user: { ...turn.user, masked: event.text } };
    case "token":
      return { ...turn, statusMessage: undefined, assistant: { ...turn.assistant, clear: turn.assistant.clear + event.text } };
    case "finding":
      return { ...turn, findings: [...turn.findings, event.finding] };
    case "status":
      return { ...turn, statusMessage: event.message };
    case "risk_unavailable":
      return { ...turn, risk_unavailable: true };
    case "decision_unavailable":
      return { ...turn, decision_unavailable: true };
    case "unrestored":
      return { ...turn, unrestored: event.tokens };
    case "masked_reply":
      return { ...turn, assistant: { ...turn.assistant, masked: event.text } };
    case "error":
      // Fail closed: the backend committed nothing. Keep the turn on screen,
      // marked failed, until the next hydrate drops it.
      return { ...turn, status: "error", error: event.message, statusMessage: undefined };
    case "done":
      return { ...turn, status: "done", statusMessage: undefined };
  }
}

function updateStreamingTurn(cache: ConversationCache, update: (t: CachedTurn) => CachedTurn): ConversationCache {
  const last = cache.turns.at(-1);
  if (!last || last.status !== "streaming") return cache;
  return { ...cache, turns: [...cache.turns.slice(0, -1), update(last)] };
}
