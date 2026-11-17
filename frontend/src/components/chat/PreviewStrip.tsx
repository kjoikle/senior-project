import { ShieldCheck, TriangleAlert } from "lucide-react";

import type { PreviewSpan } from "@/api";
import { cn } from "@/lib/utils";
import type { MaskPreviewState } from "@/state/useMaskPreview";

/** What will be masked in the draft, one chip per distinct spelling. Clicking a
 * chip toggles sending that spelling as is for the rest of the conversation.
 * The chip's state comes from `keepClear` (the user's choice), not the preview,
 * so it flips immediately while the next preview loads. */
export function PreviewStrip({
  draft,
  state,
  keepClear,
  onToggle,
}: {
  draft: string;
  state: MaskPreviewState;
  keepClear: ReadonlySet<string>;
  onToggle: (spelling: string) => void;
}) {
  if (!draft.trim()) return null;
  if (state.error) {
    return <p className="px-1 text-xs text-muted-foreground">Masking preview unavailable. Everything detected will still be masked.</p>;
  }
  const spans = distinctBySpelling(state.preview?.spans ?? []);
  // With a rewriter (the LLM detector), spans index into its rephrasing, not the draft.
  const rewritten = state.preview?.rewritten ?? null;
  const source = rewritten ?? state.previewText;
  const rephrased = rewritten !== null && rewritten !== state.previewText && (
    <p className={cn("px-1 text-xs text-muted-foreground transition-opacity", state.pending && "opacity-60")}>
      Rephrased before sending: <span className="text-foreground">{state.preview?.masked}</span>
    </p>
  );
  if (spans.length === 0) {
    return state.pending && !rephrased ? null : (
      <>
        {rephrased}
        {!state.pending && (
          <p className="flex items-center gap-1.5 px-1 text-xs text-muted-foreground">
            <ShieldCheck className="size-3.5" /> Nothing to mask detected.
          </p>
        )}
      </>
    );
  }

  return (
    <>
      {rephrased}
      <div className={cn("flex flex-wrap items-center gap-1.5 px-1 transition-opacity", state.pending && "opacity-60")}>
        <span className="text-xs text-muted-foreground">Masked before sending:</span>
        {spans.map((span) => {
          const clear = keepClear.has(span.spelling);
          const label = source.slice(span.start, span.end);
          const title = clear
            ? span.previously_masked
              ? "Sent as is. It was masked earlier in this chat, so the provider can connect the two. Click to mask again."
              : "Sent as is by your choice. Click to mask again."
            : `Sent as ${span.placeholder ?? span.entity_type}. Click to send as is in this chat.`;
          return (
            <button
              key={span.spelling}
              type="button"
              onClick={() => onToggle(span.spelling)}
              title={title}
              aria-pressed={clear}
              className={cn(
                "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs",
                clear
                  ? "border border-dashed border-muted-foreground/50 text-muted-foreground"
                  : "bg-placeholder text-placeholder-foreground",
              )}
            >
              {clear && span.previously_masked && <TriangleAlert className="size-3" />}
              <span>{label}</span>
              <span className="font-mono text-[0.8em] opacity-70">{clear ? "sent as is" : span.entity_type}</span>
            </button>
          );
        })}
      </div>
    </>
  );
}

function distinctBySpelling(spans: PreviewSpan[]): PreviewSpan[] {
  const seen = new Set<string>();
  return spans.filter((s) => !seen.has(s.spelling) && seen.add(s.spelling));
}
