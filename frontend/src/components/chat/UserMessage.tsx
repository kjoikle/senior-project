import { useState } from "react";

import type { CachedTurn } from "@/state/conversation";
import { MaskedText } from "./MaskedText";
import { ViewToggle } from "./ViewToggle";

export function UserMessage({ turn }: { turn: CachedTurn }) {
  const [showMasked, setShowMasked] = useState(false);
  const masked = turn.user.masked;

  return (
    <div className="flex flex-col items-end gap-1.5">
      <div
        className={
          "max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-sm px-4 py-2.5 text-sm " +
          (showMasked ? "border border-dashed border-placeholder-foreground/40 bg-card" : "bg-primary text-primary-foreground")
        }
      >
        {showMasked && masked ? <MaskedText text={masked} /> : turn.user.clear}
      </div>
      {showMasked && turn.kept_clear.length > 0 && (
        <p className="max-w-[85%] text-right text-xs text-muted-foreground">
          Sent as is by your choice: {turn.kept_clear.join(", ")}
        </p>
      )}
      <ViewToggle label="What the provider saw" checked={showMasked} onCheckedChange={setShowMasked} disabled={!masked} />
    </div>
  );
}
