import { Plus, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, Outlet, useOutletContext } from "react-router-dom";

import { ConversationSidebar } from "@/components/sidebar/ConversationSidebar";
import { Button } from "@/components/ui/button";
import { config } from "@/config";
import { useConversations } from "@/state/useConversations";

/** What the shell lends its pages: chat pages refresh the sidebar after a turn
 * commits, and report while a reply streams so switching chats is blocked. */
export type ShellContext = {
  refreshConversations: () => Promise<void>;
  setBusy: (busy: boolean) => void;
};

export function useShell(): ShellContext {
  return useOutletContext<ShellContext>();
}

export function AppShell() {
  const { state, refresh, remove } = useConversations();
  const [busy, setBusy] = useState(false);
  const context = useMemo<ShellContext>(() => ({ refreshConversations: refresh, setBusy }), [refresh]);

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b bg-card px-4">
        <Link to="/" className="flex items-center gap-2 font-semibold">
          <ShieldCheck className="size-5" /> Privacy Layer
        </Link>
        {config.apiMode === "mock" && (
          <span
            className="rounded-md border border-dashed px-1.5 py-0.5 text-xs text-muted-foreground"
            title="Static data: the masked text and replies are canned and won't match what you type."
          >
            mock data
          </span>
        )}
        <div className="ml-auto">
          {busy ? (
            <Button variant="outline" size="sm" disabled title="Wait for the reply to finish">
              <Plus /> New chat
            </Button>
          ) : (
            <Button asChild variant="outline" size="sm">
              <Link to="/">
                <Plus /> New chat
              </Link>
            </Button>
          )}
        </div>
      </header>
      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-64 shrink-0 flex-col border-r bg-muted/30 lg:flex">
          <ConversationSidebar state={state} busy={busy} onDelete={remove} />
        </aside>
        <main className="min-w-0 flex-1">
          <Outlet context={context} />
        </main>
      </div>
    </div>
  );
}

export function CenteredMessage({ children }: { children: React.ReactNode }) {
  return <div className="flex h-full items-center justify-center p-6 text-center text-sm text-muted-foreground">{children}</div>;
}
