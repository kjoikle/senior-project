import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { client, NotFoundError } from "@/api";
import { conversationReducer, emptyCache, isStreaming } from "./conversation";

export type LoadState = "loading" | "ready" | "not-found" | "failed";

export function useConversation(conversationId: string) {
  const [cache, dispatch] = useReducer(conversationReducer, emptyCache);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const abortRef = useRef<AbortController | null>(null);

  const hydrate = useCallback(async () => {
    try {
      dispatch({ kind: "hydrate", view: await client.getConversation(conversationId) });
      setLoadState("ready");
    } catch (e) {
      setLoadState(e instanceof NotFoundError ? "not-found" : "failed");
    }
  }, [conversationId]);

  useEffect(() => {
    setLoadState("loading");
    void hydrate();
    return () => abortRef.current?.abort();
  }, [hydrate]);

  const send = useCallback(
    async (text: string) => {
      const controller = new AbortController();
      abortRef.current = controller;
      dispatch({ kind: "userSent", tempId: `pending-${Date.now()}`, text });
      let completed = false;
      try {
        for await (const event of client.sendMessage({ conversation_id: conversationId, text }, controller.signal)) {
          dispatch({ kind: "event", event });
          if (event.type === "done") completed = true;
          if (event.type === "done" || event.type === "error") break;
        }
        if (!completed) dispatch({ kind: "streamFailed", message: "The connection closed before the reply finished." });
      } catch (e) {
        if (controller.signal.aborted) return;
        dispatch({ kind: "streamFailed", message: e instanceof Error ? e.message : String(e) });
      }
      // Pick up what the backend committed (entity counts, inferences).
      if (completed) await hydrate();
    },
    [conversationId, hydrate],
  );

  return { cache, loadState, busy: isStreaming(cache), send };
}
