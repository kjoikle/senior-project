import { useCallback, useEffect, useState } from "react";

import { client, type ConversationSummary } from "@/api";

export type ConversationsState =
  | { kind: "loading" }
  | { kind: "ready"; conversations: ConversationSummary[] }
  | { kind: "failed" };

/** The sidebar's conversation list. Refetched after a turn commits or a chat is
 * deleted; the backend leaves out chats with no turns. */
export function useConversations() {
  const [state, setState] = useState<ConversationsState>({ kind: "loading" });

  const refresh = useCallback(async () => {
    try {
      setState({ kind: "ready", conversations: await client.listConversations() });
    } catch {
      setState({ kind: "failed" });
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const remove = useCallback(
    async (id: string) => {
      await client.deleteConversation(id);
      await refresh();
    },
    [refresh],
  );

  return { state, refresh, remove };
}
