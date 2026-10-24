import { SendHorizontal } from "lucide-react";
import type { FormEvent, KeyboardEvent, ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

/** Controlled: the page owns the draft so it can preview its masking. */
export function Composer({
  text,
  onTextChange,
  onSend,
  disabled,
  preview,
}: {
  text: string;
  onTextChange: (text: string) => void;
  onSend: (text: string) => void;
  disabled: boolean;
  preview?: ReactNode;
}) {
  function submit(e?: FormEvent) {
    e?.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    onTextChange("");
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
  }

  return (
    <form onSubmit={submit} className="mx-auto flex w-full max-w-3xl flex-col gap-1.5 px-4 pb-4">
      {preview}
      <div className="flex items-end gap-2">
        <Textarea
          value={text}
          onChange={(e) => onTextChange(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Message… personal details are masked before anything leaves your machine"
          aria-label="Message"
          rows={2}
          className="max-h-48 min-h-12 resize-none bg-card"
        />
        <Button type="submit" size="icon" disabled={disabled || !text.trim()} aria-label="Send">
          <SendHorizontal />
        </Button>
      </div>
    </form>
  );
}
