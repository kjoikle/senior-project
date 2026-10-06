import { useEffect, useRef } from "react";

import type { CachedTurn } from "@/state/conversation";
import { AssistantMessage } from "./AssistantMessage";
import { UserMessage } from "./UserMessage";

export function MessageList({ turns }: { turns: CachedTurn[] }) {
  const endRef = useRef<HTMLDivElement>(null);
  const last = turns.at(-1);

  // Follow the stream, but only once a link to #turn-<id> has been honored.
  useEffect(() => {
    if (window.location.hash) return;
    endRef.current?.scrollIntoView({ block: "end" });
  }, [turns.length, last?.assistant.clear]);

  useEffect(() => {
    const hash = window.location.hash.slice(1);
    if (hash) document.getElementById(hash)?.scrollIntoView({ block: "start" });
  }, [turns.length > 0]);

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-6">
      {turns.map((turn) => (
        <section key={turn.id} id={`turn-${turn.id}`} className="flex scroll-mt-4 flex-col gap-4">
          <UserMessage turn={turn} />
          <AssistantMessage turn={turn} />
        </section>
      ))}
      <div ref={endRef} />
    </div>
  );
}
