import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { client, NotFoundError } from "@/api";
import { conversationReducer, emptyCache, isStreaming } from "./conversation";

export type LoadState = "loading" | "ready" | "not-found" | "failed";

/** `onCommitted` runs after a turn commits (the sidebar refreshes its list). */
export function useConversation(conversationId: string, onCommitted?: () => void) {
  const [cache, dispatch] = useReducer(conversationReducer, emptyCache);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const abortRef = useRef<AbortController | null>(null);
  // Spellings the user chose to send as is. The committed set comes from the
  // backend on load; toggles are a pending choice until a turn commits them.
  const [keepClear, setKeepClear] = useState<ReadonlySet<string>>(new Set());

  const hydrate = useCallback(async (seedKeepClear = false) => {
    try {
      const view = await client.getConversation(conversationId);
      dispatch({ kind: "hydrate", view });
      if (seedKeepClear) setKeepClear(new Set(view.kept_clear));
      setLoadState("ready");
    } catch (e) {
      setLoadState(e instanceof NotFoundError ? "not-found" : "failed");
    }
  }, [conversationId]);

  useEffect(() => {
    setLoadState("loading");
    void hydrate(true);
    return () => abortRef.current?.abort();
  }, [hydrate]);

  const toggleKeepClear = useCallback((spelling: string) => {
    setKeepClear((prev) => {
      const next = new Set(prev);
      if (!next.delete(spelling)) next.add(spelling);
      return next;
    });
  }, []);

  const send = useCallback(
    async (text: string) => {
      const controller = new AbortController();
      abortRef.current = controller;
      dispatch({ kind: "userSent", tempId: `pending-${Date.now()}`, text });
      let completed = false;
      try {
        for await (const event of client.sendMessage(
          { conversation_id: conversationId, text, keep_clear: [...keepClear] },
          controller.signal,
        )) {
          dispatch({ kind: "event", event });
          if (event.type === "done") completed = true;
          if (event.type === "done" || event.type === "error") break;
        }
        if (!completed) dispatch({ kind: "streamFailed", message: "The connection closed before the reply finished." });
      } catch (e) {
        if (controller.signal.aborted) return;
        dispatch({ kind: "streamFailed", message: e instanceof Error ? e.message : String(e) });
      }
      // Pick up what the backend committed (entity counts, turn ids).
      if (completed) {
        await hydrate();
        onCommitted?.();
      }
    },
    [conversationId, hydrate, keepClear, onCommitted],
  );

  return { cache, loadState, busy: isStreaming(cache), send, keepClear, toggleKeepClear };
}
