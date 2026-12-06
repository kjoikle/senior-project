import { LoaderCircle, ShieldCheck, TriangleAlert } from "lucide-react";

import type { PreviewSpan } from "@/api";
import { chipState, entityLabel, type ChipState, type MaskChoices } from "@/lib/maskChoice";
import { cn } from "@/lib/utils";
import type { MaskPreviewState } from "@/state/useMaskPreview";

/** What will happen to each detected item in the draft, one chip per distinct
 * spelling. With smart masking, the local model's "only the topic" items start
 * out sent as is. Clicking any chip flips it between masked and sent as is.
 * The chip's state comes from the user's choices first, so it flips
 * immediately while the next preview loads. */
export function PreviewStrip({
  draft,
  state,
  choices,
  onToggle,
}: {
  draft: string;
  state: MaskPreviewState;
  choices: MaskChoices;
  onToggle: (span: PreviewSpan) => void;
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
  const unavailable = state.preview?.decision_unavailable && (
    <p className="flex items-center gap-1.5 px-1 text-xs text-amber-700 dark:text-amber-400">
      <TriangleAlert className="size-3.5 shrink-0" />
      The local model is unavailable, so everything detected will be masked. You can turn off Smart masking at the top.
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
    <div className="flex flex-col gap-1">
      {rephrased}
      {unavailable}
      <div className={cn("flex flex-wrap items-center gap-1.5 px-1 transition-opacity", state.pending && "opacity-60")}>
        <span className="text-xs text-muted-foreground">Before sending:</span>
        {spans.map((span) => (
          <Chip key={span.spelling} span={span} label={source.slice(span.start, span.end)} state={chipState(span, choices)} onToggle={onToggle} />
        ))}
      </div>
      <p className="flex items-center gap-1.5 px-1 text-[0.7rem] text-muted-foreground">
        {state.deciding ? (
          <>
            <LoaderCircle className="size-3 animate-spin" /> Checking which details are about you…
          </>
        ) : (
          "Click an item to switch between masked and sent as is. Choices last for this chat."
        )}
      </p>
    </div>
  );
}

function Chip({
  span,
  label,
  state,
  onToggle,
}: {
  span: PreviewSpan;
  label: string;
  state: ChipState;
  onToggle: (span: PreviewSpan) => void;
}) {
  const type = entityLabel(span.entity_type);
  const masked = state === "masked";
  const note = masked ? (span.placeholder ?? type) : state === "auto-clear" ? "topic · sent as is" : "sent as is · your choice";
  const title = masked
    ? `Sent as ${span.placeholder ?? `a ${type} placeholder`}. Click to send it as is in this chat.`
    : state === "auto-clear"
      ? `Looks like the topic of your question, not something about you, so it's sent as is. Click to mask it (${type}).`
      : span.previously_masked
        ? "Sent as is by your choice. It was masked earlier in this chat, so the provider can connect the two. Click to mask again."
        : "Sent as is by your choice. Click to mask it again.";
  return (
    <button
      type="button"
      onClick={() => onToggle(span)}
      title={title}
      aria-pressed={!masked}
      aria-label={`${label}: ${masked ? `masked as ${type}` : "sent as is"}`}
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs",
        masked
          ? "bg-placeholder text-placeholder-foreground"
          : "border border-dashed border-muted-foreground/50 text-muted-foreground",
      )}
    >
      {state === "user-clear" && span.previously_masked && <TriangleAlert className="size-3" />}
      <span>{label}</span>
      <span className={cn("text-[0.8em] opacity-70", masked && span.placeholder && "font-mono")}>
        {masked && span.placeholder ? `→ ${note}` : note}
      </span>
    </button>
  );
}

function distinctBySpelling(spans: PreviewSpan[]): PreviewSpan[] {
  const seen = new Set<string>();
  return spans.filter((s) => !seen.has(s.spelling) && seen.add(s.spelling));
}
