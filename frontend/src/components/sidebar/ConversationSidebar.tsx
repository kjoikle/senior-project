import { Trash2 } from "lucide-react";
import { NavLink, useMatch, useNavigate } from "react-router-dom";

import type { ConversationSummary } from "@/api";
import { MaskedText } from "@/components/chat/MaskedText";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { ConversationsState } from "@/state/useConversations";

const BUSY_HINT = "Wait for the reply to finish";

export function ConversationSidebar({
  state,
  busy,
  onDelete,
}: {
  state: ConversationsState;
  busy: boolean;
  onDelete: (id: string) => Promise<void>;
}) {
  const navigate = useNavigate();
  const currentId = useMatch("/c/:id/*")?.params.id;

  async function remove(conversation: ConversationSummary) {
    if (!window.confirm("Delete this chat? Its history and masked details are removed from the privacy layer.")) return;
    try {
      await onDelete(conversation.id);
    } catch {
      window.alert("Couldn't delete the chat.");
      return;
    }
    if (conversation.id === currentId) navigate("/");
  }

  return (
    <nav aria-label="Conversations" className="flex min-h-0 flex-col gap-1 overflow-y-auto p-2">
      {state.kind === "loading" && <p className="p-2 text-sm text-muted-foreground">Loading chats…</p>}
      {state.kind === "failed" && <p className="p-2 text-sm text-muted-foreground">Couldn't load chats.</p>}
      {state.kind === "ready" && state.conversations.length === 0 && (
        <p className="p-2 text-sm text-muted-foreground">No chats yet.</p>
      )}
      {state.kind === "ready" &&
        state.conversations.map((conversation) => (
          <div
            key={conversation.id}
            className={cn(
              "group flex items-center gap-1 rounded-md hover:bg-accent",
              conversation.id === currentId && "bg-accent",
            )}
          >
            <NavLink
              to={`/c/${conversation.id}`}
              aria-current={conversation.id === currentId ? "page" : undefined}
              aria-disabled={busy || undefined}
              title={busy ? BUSY_HINT : undefined}
              onClick={(e) => busy && e.preventDefault()}
              className={cn("min-w-0 flex-1 px-2 py-1.5 text-sm", busy && "cursor-not-allowed opacity-60")}
            >
              <span className="block truncate">
                <MaskedText text={conversation.title} />
              </span>
              <span className="block text-xs text-muted-foreground">{timeAgo(conversation.updated_at)}</span>
            </NavLink>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="Delete chat"
              title={busy ? BUSY_HINT : "Delete chat"}
              disabled={busy}
              onClick={() => void remove(conversation)}
              className="mr-1 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
            >
              <Trash2 />
            </Button>
          </div>
        ))}
    </nav>
  );
}

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

// [unit, seconds per unit, used below this many seconds]
const UNITS = [
  ["minute", 60, 3600],
  ["hour", 3600, 86400],
  ["day", 86400, 7 * 86400],
] as const;

function timeAgo(iso: string): string {
  const seconds = (Date.parse(iso) - Date.now()) / 1000;
  if (Math.abs(seconds) < 60) return "just now";
  const unit = UNITS.find(([, , below]) => Math.abs(seconds) < below);
  return unit ? relative.format(Math.round(seconds / unit[1]), unit[0]) : new Date(iso).toLocaleDateString();
}
