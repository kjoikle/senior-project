import { ListChecks } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { DEMO_CONVERSATION_ID } from "@/api/mock/fixtures";
import { CenteredMessage, useShell } from "@/components/AppShell";
import { Composer } from "@/components/chat/Composer";
import { MessageList } from "@/components/chat/MessageList";
import { PreviewStrip } from "@/components/chat/PreviewStrip";
import { FindingsPanel } from "@/components/findings/FindingsPanel";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { config } from "@/config";
import { useConversation } from "@/state/useConversation";
import { useMaskPreview } from "@/state/useMaskPreview";

export function ChatPage({ id }: { id: string }) {
  const { refreshConversations, setBusy, smartMasking } = useShell();
  const { cache, loadState, busy, send, choices, toggleMasking } = useConversation(id, refreshConversations);
  const [draft, setDraft] = useState("");
  const preview = useMaskPreview(id, loadState === "ready" ? draft : "", choices, smartMasking);

  // Leaving mid-reply would abort the turn, so the shell blocks switching chats.
  useEffect(() => {
    setBusy(busy);
    return () => setBusy(false);
  }, [busy, setBusy]);

  if (loadState === "loading") return <CenteredMessage>Loading…</CenteredMessage>;
  if (loadState === "not-found") return <CenteredMessage>This conversation doesn't exist (the backend may have restarted). <Link className="ml-1 underline" to="/">Start a new chat</Link></CenteredMessage>;
  if (loadState === "failed") return <CenteredMessage>Couldn't reach the privacy layer backend.</CenteredMessage>;

  const panel = <FindingsPanel conversationId={id} turns={cache.turns} entityCounts={cache.view?.entity_counts ?? {}} />;
  const findingCount = cache.turns.reduce((n, t) => n + t.findings.length, 0);

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex justify-end px-4 pt-3 lg:hidden">
          <Sheet>
            <SheetTrigger asChild>
              <Button variant="outline" size="sm">
                <ListChecks /> Findings ({findingCount})
              </Button>
            </SheetTrigger>
            <SheetContent className="overflow-y-auto">
              <SheetTitle className="sr-only">Privacy findings</SheetTitle>
              {panel}
            </SheetContent>
          </Sheet>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {cache.turns.length === 0 ? (
            <CenteredMessage>
              <div className="flex flex-col gap-2">
                <p>Personal details are masked before your message leaves this machine.</p>
                {config.apiMode === "mock" && (
                  <Link className="underline" to={`/c/${DEMO_CONVERSATION_ID}`}>
                    Open the demo conversation
                  </Link>
                )}
              </div>
            </CenteredMessage>
          ) : (
            <MessageList turns={cache.turns} />
          )}
        </div>
        <Composer
          text={draft}
          onTextChange={setDraft}
          onSend={(text) => {
            // Decide only when the user saw the model's preview of exactly this text.
            // Otherwise (sent mid-check, or the preview failed) mask everything
            // detected, so a stale preview can only lead to more masking.
            const shown = preview.preview;
            void send(text, smartMasking && !!shown?.decided && preview.previewText.trim() === text);
          }}
          disabled={busy}
          preview={<PreviewStrip draft={draft} state={preview} choices={choices} onToggle={toggleMasking} />}
        />
      </div>
      <aside className="hidden w-80 shrink-0 overflow-y-auto border-l bg-muted/30 lg:block xl:w-96">{panel}</aside>
    </div>
  );
}
