import { useEffect, useRef, useState } from "react";

import { client, type MaskPreview } from "@/api";
import type { MaskChoices } from "@/lib/maskChoice";

export const PREVIEW_DEBOUNCE_MS = 300;
/** The decision model is slow, so it waits for a longer pause in typing. */
export const DECIDE_DEBOUNCE_MS = 1000;

export interface MaskPreviewState {
  /** The latest preview, for the draft in `previewText`. Kept while a newer one loads. */
  preview: MaskPreview | null;
  previewText: string;
  pending: boolean;
  /** The fast preview is shown and the decision model's is still loading. */
  deciding: boolean;
  error: boolean;
}

const idle: MaskPreviewState = { preview: null, previewText: "", pending: false, deciding: false, error: false };

const keyOf = (set: ReadonlySet<string>) => [...set].sort().join("\n");
const listOf = (key: string) => (key ? key.split("\n") : []);

/** Dry-runs masking on the draft once typing pauses. Display only: a stale or
 * failed preview never blocks sending, because the backend masks anything not
 * explicitly kept clear.
 *
 * With `decide`, it runs in two phases: a fast pass (the detector alone, so
 * everything is shown masked) after a short pause, then the decision model's
 * preview after a longer one. A choice toggled on a draft that already has the
 * model's preview skips the fast pass: the backend caches the decision by text,
 * so the full preview comes back quickly and doesn't flash the old state. */
export function useMaskPreview(
  conversationId: string,
  text: string,
  { keepClear, maskAnyway }: MaskChoices,
  decide: boolean,
): MaskPreviewState {
  const [state, setState] = useState<MaskPreviewState>(idle);
  // String keys, so a new Set with the same contents doesn't refetch.
  const keepKey = keyOf(keepClear);
  const maskKey = keyOf(maskAnyway);
  const decidedText = useRef<string | null>(null);

  useEffect(() => {
    if (!text.trim()) {
      decidedText.current = null;
      setState(idle);
      return;
    }
    setState((s) => ({ ...s, pending: true }));
    const controller = new AbortController();
    const request = { text, keep_clear: listOf(keepKey), mask_anyway: listOf(maskKey) };
    let fullDone = false;
    const fail = () => {
      if (!controller.signal.aborted) setState((s) => ({ ...s, pending: false, deciding: false, error: true }));
    };

    const fullPass = () =>
      client
        .previewMessage(conversationId, { ...request, decide: true }, controller.signal)
        .then((preview) => {
          fullDone = true;
          decidedText.current = text;
          setState({ preview, previewText: text, pending: false, deciding: false, error: false });
        })
        .catch(fail);
    const fastPass = () =>
      client
        .previewMessage(conversationId, { ...request, decide: false }, controller.signal)
        .then((preview) => {
          if (!fullDone) setState({ preview, previewText: text, pending: decide, deciding: decide, error: false });
        })
        .catch(fail);

    const timers: ReturnType<typeof setTimeout>[] = [];
    if (!decide) {
      decidedText.current = null;
      timers.push(setTimeout(fastPass, PREVIEW_DEBOUNCE_MS));
    } else if (decidedText.current === text) {
      timers.push(setTimeout(fullPass, PREVIEW_DEBOUNCE_MS));
    } else {
      timers.push(setTimeout(fastPass, PREVIEW_DEBOUNCE_MS), setTimeout(fullPass, DECIDE_DEBOUNCE_MS));
    }
    return () => {
      timers.forEach(clearTimeout);
      controller.abort();
    };
  }, [conversationId, text, keepKey, maskKey, decide]);

  return state;
}
