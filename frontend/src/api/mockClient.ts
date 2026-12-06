// In-browser fake backend. Behaves like the planned HTTP API: owns the
// conversations, streams events for a turn, and commits the turn only after
// `done`. Conversations persist in sessionStorage so reloads rehydrate.

import type {
  AppSettings,
  ChatClient,
  ChatRequest,
  ConversationCreated,
  ConversationSummary,
  ConversationView,
  Event,
  InferenceReport,
  MaskPreview,
  PreviewRequest,
} from "./client";
import { NotFoundError } from "./client";
import {
  DEMO_CONVERSATION_ID,
  SCRIPTED_TURN,
  SEED_INFERENCES,
  previewForMock,
  seedConversation,
  unmaskForMock,
} from "./mock/fixtures";

const STORAGE_KEY = "privacy-layer:mock-conversations";
const ACTIVITY_KEY = "privacy-layer:mock-activity";

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (ms <= 0) return resolve();
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(signal.reason);
    });
  });

function newId(): string {
  return globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2);
}

export class MockChatClient implements ChatClient {
  private readonly delayMs: number;
  private conversations: Map<string, ConversationView>;
  // ISO time of each conversation's last committed turn (the backend's updated_at).
  private activity: Map<string, string>;

  constructor({ delayMs = 30 }: { delayMs?: number } = {}) {
    this.delayMs = delayMs;
    this.conversations = this.load(STORAGE_KEY);
    this.activity = this.load(ACTIVITY_KEY);
    if (!this.conversations.has(DEMO_CONVERSATION_ID)) {
      this.conversations.set(DEMO_CONVERSATION_ID, seedConversation());
      this.activity.set(DEMO_CONVERSATION_ID, new Date(Date.now() - 86_400_000).toISOString());
    }
  }

  async health(): Promise<boolean> {
    return true;
  }

  async getSettings(): Promise<AppSettings> {
    return { decision_available: true };
  }

  async listConversations(): Promise<ConversationSummary[]> {
    await sleep(this.delayMs);
    return [...this.conversations.values()]
      .filter((view) => view.turns.length > 0)
      .map((view) => ({
        id: view.id,
        title: view.turns[0].user.masked,
        updated_at: this.activity.get(view.id) ?? new Date(0).toISOString(),
        turn_count: view.turns.length,
      }))
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }

  async createConversation(): Promise<ConversationCreated> {
    const id = newId();
    this.conversations.set(id, { id, turns: [], entity_counts: {}, kept_clear: [] });
    this.persist();
    return { id };
  }

  async getConversation(id: string): Promise<ConversationView> {
    await sleep(this.delayMs * 5);
    const view = this.conversations.get(id);
    if (!view) throw new NotFoundError(`Unknown conversation ${id}`);
    return structuredClone(view);
  }

  async deleteConversation(id: string): Promise<void> {
    if (!this.conversations.delete(id)) throw new NotFoundError(`Unknown conversation ${id}`);
    this.activity.delete(id);
    this.persist();
  }

  // Like the real endpoint, slow: a local model reads the whole conversation.
  async getInferences(conversationId: string, signal?: AbortSignal): Promise<InferenceReport> {
    const view = this.conversations.get(conversationId);
    if (!view) throw new NotFoundError(`Unknown conversation ${conversationId}`);
    await sleep(this.delayMs * 40, signal);
    const seeded = conversationId === DEMO_CONVERSATION_ID ? seedConversation().turns.length : 0;
    const inferences = conversationId === DEMO_CONVERSATION_ID ? structuredClone(SEED_INFERENCES) : [];
    if (view.turns.length > seeded) inferences.push(SCRIPTED_TURN.inference);
    return { inferences, turn_count: view.turns.length };
  }

  async previewMessage(conversationId: string, request: PreviewRequest, signal?: AbortSignal): Promise<MaskPreview> {
    if (!this.conversations.has(conversationId)) throw new NotFoundError(`Unknown conversation ${conversationId}`);
    const decide = request.decide ?? true;
    // Like the real decision model, the full pass is much slower than the fast one.
    await sleep(this.delayMs * (decide ? 25 : 3), signal);
    return previewForMock(request.text, request.keep_clear ?? [], request.mask_anyway ?? [], decide);
  }

  // The scripted reply ignores keep_clear; only the preview reflects it.
  async *sendMessage(request: ChatRequest, signal?: AbortSignal): AsyncIterable<Event> {
    const view = this.conversations.get(request.conversation_id);
    if (!view) {
      yield { type: "error", message: `Unknown conversation ${request.conversation_id}` };
      return;
    }
    const turnId = newId();
    const { userMasked, replyMasked, findings } = SCRIPTED_TURN;

    yield { type: "masked", turn_id: turnId, text: userMasked };
    await sleep(this.delayMs * 10, signal);

    // Stream the clear reply word by word; findings land partway through,
    // like the real risk branch that runs concurrently with tokens.
    const words = unmaskForMock(replyMasked).split(/(?<=\s)/);
    const findingsAt = Math.floor(words.length / 3);
    for (const [i, word] of words.entries()) {
      if (i === findingsAt) {
        for (const finding of findings) yield { type: "finding", finding };
      }
      yield { type: "token", text: word };
      await sleep(this.delayMs, signal);
    }
    yield { type: "masked_reply", text: replyMasked };

    // Commit only after the whole turn succeeded.
    view.turns.push({
      id: turnId,
      user: { role: "user", clear: request.text, masked: userMasked },
      assistant: { role: "assistant", clear: unmaskForMock(replyMasked), masked: replyMasked },
      findings: [...findings],
      unrestored: [],
      kept_clear: [],
      risk_unavailable: false,
      decision_unavailable: false,
    });
    for (const [type, n] of Object.entries(SCRIPTED_TURN.newEntities)) {
      view.entity_counts[type] = (view.entity_counts[type] ?? 0) + n;
    }
    this.activity.set(view.id, new Date().toISOString());
    this.persist();
    yield { type: "done" };
  }

  private load<T>(key: string): Map<string, T> {
    try {
      const raw = sessionStorage.getItem(key);
      if (raw) return new Map(Object.entries(JSON.parse(raw) as Record<string, T>));
    } catch {
      // Storage unavailable or corrupt: start fresh.
    }
    return new Map();
  }

  private persist(): void {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(Object.fromEntries(this.conversations)));
      sessionStorage.setItem(ACTIVITY_KEY, JSON.stringify(Object.fromEntries(this.activity)));
    } catch {
      // Best effort; the mock still works in memory.
    }
  }
}
