import { describe, expect, it } from "vitest";

import type { ConversationView, Event } from "@/api";
import { conversationReducer, emptyCache, isStreaming, type Action, type ConversationCache } from "./conversation";

const view: ConversationView = {
  id: "c1",
  turns: [
    {
      id: "t1",
      user: { role: "user", clear: "I'm Alice", masked: "I'm [PERSON_1]" },
      assistant: { role: "assistant", clear: "Hi Alice", masked: "Hi [PERSON_1]" },
      findings: [],
      unrestored: [],
      kept_clear: [],
      risk_unavailable: false,
      decision_unavailable: false,
    },
  ],
  entity_counts: { PERSON: 1 },
  kept_clear: [],
};

const run = (actions: Action[], start: ConversationCache = emptyCache) => actions.reduce(conversationReducer, start);
const events = (...es: Event[]): Action[] => es.map((event) => ({ kind: "event", event }));

describe("conversationReducer", () => {
  it("hydrates every turn as done", () => {
    const cache = run([{ kind: "hydrate", view }]);
    expect(cache.view?.entity_counts).toEqual({ PERSON: 1 });
    expect(cache.turns).toHaveLength(1);
    expect(cache.turns[0].status).toBe("done");
  });

  it("builds a turn from masked -> tokens -> finding -> masked_reply -> done", () => {
    const cache = run([
      { kind: "hydrate", view },
      { kind: "userSent", tempId: "tmp", text: "I live in Boston" },
      ...events(
        { type: "masked", turn_id: "t2", text: "I live in [LOCATION_1]" },
        { type: "status", message: "Waiting for model…" },
        { type: "token", text: "Nice " },
        { type: "finding", finding: { category: "routine_location", description: "city", severity: "medium", quote: null, suggestion: null } },
        { type: "token", text: "city!" },
      ),
    ]);
    expect(isStreaming(cache)).toBe(true);
    const turn = cache.turns[1];
    expect(turn.id).toBe("t2");
    expect(turn.user).toEqual({ role: "user", clear: "I live in Boston", masked: "I live in [LOCATION_1]" });
    expect(turn.assistant.clear).toBe("Nice city!");
    expect(turn.statusMessage).toBeUndefined();
    expect(turn.findings).toHaveLength(1);

    const done = run(events({ type: "masked_reply", text: "Nice city!" }, { type: "done" }), cache);
    expect(done.turns[1].assistant.masked).toBe("Nice city!");
    expect(done.turns[1].status).toBe("done");
    expect(isStreaming(done)).toBe(false);
  });

  it("marks the turn when risk analysis was unavailable", () => {
    const cache = run([
      { kind: "hydrate", view },
      { kind: "userSent", tempId: "tmp", text: "Hi" },
      ...events({ type: "masked", turn_id: "t2", text: "Hi" }, { type: "risk_unavailable" }, { type: "done" }),
    ]);
    expect(cache.turns[1].risk_unavailable).toBe(true);
    expect(cache.turns[1].status).toBe("done");
  });

  it("records unrestored tokens on the streaming turn", () => {
    const cache = run([
      { kind: "hydrate", view },
      { kind: "userSent", tempId: "tmp", text: "Write Alice a note" },
      ...events(
        { type: "masked", turn_id: "t2", text: "Write [PERSON_1] a note" },
        { type: "token", text: "Dear Alice, from [CEO_NAME]" },
        { type: "unrestored", tokens: ["[CEO_NAME]"] },
        { type: "masked_reply", text: "Dear [PERSON_1], from [CEO_NAME]" },
        { type: "done" },
      ),
    ]);
    expect(cache.turns[0].unrestored).toEqual([]);
    expect(cache.turns[1].unrestored).toEqual(["[CEO_NAME]"]);
  });

  it("marks the in-flight turn failed on error and leaves earlier turns alone", () => {
    const cache = run([
      { kind: "hydrate", view },
      { kind: "userSent", tempId: "tmp", text: "hi" },
      ...events({ type: "error", message: "detector crashed" }),
    ]);
    expect(cache.turns[0].status).toBe("done");
    expect(cache.turns[1]).toMatchObject({ status: "error", error: "detector crashed" });
  });

  it("drops a failed turn on the next hydrate (backend committed nothing)", () => {
    const cache = run([
      { kind: "hydrate", view },
      { kind: "userSent", tempId: "tmp", text: "hi" },
      { kind: "streamFailed", message: "network" },
      { kind: "hydrate", view },
    ]);
    expect(cache.turns.map((t) => t.id)).toEqual(["t1"]);
  });

  it("ignores events when no turn is streaming", () => {
    const cache = run([{ kind: "hydrate", view }]);
    expect(run(events({ type: "token", text: "stray" }), cache)).toBe(cache);
  });
});
