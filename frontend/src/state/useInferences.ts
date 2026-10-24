import { useCallback, useEffect, useState } from "react";

import { client, type InferenceReport } from "@/api";

export type InferencesState =
  | { kind: "loading" }
  | { kind: "ready"; report: InferenceReport }
  | { kind: "failed" };

/** The conversation's inference profile, fetched when the report page opens.
 * The backend computes it on demand and caches it until the next turn. */
export function useInferences(conversationId: string) {
  const [state, setState] = useState<InferencesState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    client
      .getInferences(conversationId, controller.signal)
      .then((report) => setState({ kind: "ready", report }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: "failed" });
      });
    return () => controller.abort();
  }, [conversationId, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { state, retry };
}
