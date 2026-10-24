import { useEffect, useState } from "react";

import { client, type MaskPreview } from "@/api";

export const PREVIEW_DEBOUNCE_MS = 300;

export interface MaskPreviewState {
  /** The latest preview, for the draft in `previewText`. Kept while a newer one loads. */
  preview: MaskPreview | null;
  previewText: string;
  pending: boolean;
  error: boolean;
}

const idle: MaskPreviewState = { preview: null, previewText: "", pending: false, error: false };

/** Dry-runs masking on the draft once typing pauses. Display only: a stale or
 * failed preview never blocks sending, because the backend masks anything not
 * explicitly kept clear. */
export function useMaskPreview(conversationId: string, text: string, keepClear: ReadonlySet<string>): MaskPreviewState {
  const [state, setState] = useState<MaskPreviewState>(idle);
  // A string key, so a new Set with the same contents doesn't refetch.
  const keepKey = [...keepClear].sort().join("\n");

  useEffect(() => {
    if (!text.trim()) {
      setState(idle);
      return;
    }
    setState((s) => ({ ...s, pending: true }));
    const controller = new AbortController();
    const timer = setTimeout(() => {
      const keep_clear = keepKey ? keepKey.split("\n") : [];
      client
        .previewMessage(conversationId, { text, keep_clear }, controller.signal)
        .then((preview) => setState({ preview, previewText: text, pending: false, error: false }))
        .catch(() => {
          if (!controller.signal.aborted) setState((s) => ({ ...s, pending: false, error: true }));
        });
    }, PREVIEW_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [conversationId, text, keepKey]);

  return state;
}
