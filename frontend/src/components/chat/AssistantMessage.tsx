import { LoaderCircle, TriangleAlert } from "lucide-react";
import { useState } from "react";

import { config } from "@/config";
import type { CachedTurn } from "@/state/conversation";
import { MaskedText } from "./MaskedText";
import { ViewToggle } from "./ViewToggle";

export function AssistantMessage({ turn }: { turn: CachedTurn }) {
  const [showMasked, setShowMasked] = useState(false);
  const { clear, masked } = turn.assistant;

  if (turn.status === "error") {
    return (
      <div role="alert" className="flex max-w-[85%] gap-3 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
        <TriangleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
        <div>
          <p className="font-medium">This message failed and was not saved.</p>
          <p className="text-muted-foreground">
            When a privacy step fails, the request stops instead of being sent unprotected. {turn.error}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-start gap-1.5">
      <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-bl-sm bg-card px-4 py-2.5 text-sm shadow-xs ring-1 ring-border">
        {showMasked && masked ? <MaskedText text={masked} /> : clear}
        {turn.status === "streaming" && !clear && (
          <span className="flex items-center gap-2 text-muted-foreground">
            <LoaderCircle className="size-3.5 animate-spin" />
            {turn.statusMessage ?? "Thinking…"}
          </span>
        )}
      </div>
      {turn.unrestored.length > 0 && (
        <p className="flex max-w-[85%] items-start gap-1.5 text-xs text-muted-foreground">
          <TriangleAlert className="mt-px size-3.5 shrink-0" />
          <span>
            {turn.unrestored.join(", ")} couldn't be matched to anything you wrote, so{" "}
            {turn.unrestored.length === 1 ? "it's" : "they're"} shown as the model wrote{" "}
            {turn.unrestored.length === 1 ? "it" : "them"}.
          </span>
        </p>
      )}
      {config.showMaskedReplies && (
        <ViewToggle label="Raw masked reply (debug)" checked={showMasked} onCheckedChange={setShowMasked} disabled={!masked} />
      )}
    </div>
  );
}
