import { FileText, LoaderCircle } from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import type { CachedTurn } from "@/state/conversation";
import { CATEGORY_LABELS, FindingCard } from "./FindingCard";
import { LEVELS, SeverityBadge } from "./SeverityBadge";

export function FindingsPanel({
  conversationId,
  turns,
  entityCounts,
}: {
  conversationId: string;
  turns: CachedTurn[];
  entityCounts: Record<string, number>;
}) {
  const latest = turns.at(-1);
  const earlier = turns.slice(0, -1).flatMap((t) => t.findings);
  const all = turns.flatMap((t) => t.findings);
  const masked = Object.values(entityCounts).reduce((a, b) => a + b, 0);

  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Privacy findings</h2>
        <Button asChild variant="outline" size="sm">
          <Link to={`/c/${conversationId}/report`}>
            <FileText /> Full report
          </Link>
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-2 text-sm">
        <div className="rounded-lg border bg-card p-3">
          <div className="text-2xl font-semibold tabular-nums">{masked}</div>
          <div className="text-xs text-muted-foreground">entities masked</div>
        </div>
        <div className="rounded-lg border bg-card p-3">
          <div className="text-2xl font-semibold tabular-nums">{all.length}</div>
          <div className="flex flex-wrap gap-1 text-xs text-muted-foreground">
            {all.length === 0
              ? "findings"
              : LEVELS.map((l) => {
                  const n = all.filter((f) => f.severity === l).length;
                  return n ? <SeverityBadge key={l} level={l}>{`${n} ${l}`}</SeverityBadge> : null;
                })}
          </div>
        </div>
      </div>

      <Separator />

      <section className="flex flex-col gap-2" aria-label="Latest message findings">
        <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Latest message</h3>
        {!latest && <p className="text-sm text-muted-foreground">Send a message to see what it reveals.</p>}
        {latest?.findings.map((f, i) => <FindingCard key={i} finding={f} />)}
        {latest?.status === "streaming" && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <LoaderCircle className="size-3.5 animate-spin" /> Analyzing…
          </p>
        )}
        {latest?.decision_unavailable && (
          <p className="text-sm text-muted-foreground">
            The local model was unavailable for this message, so everything detected was masked.
          </p>
        )}
        {latest?.risk_unavailable && (
          <p className="text-sm text-muted-foreground">
            Risk analysis unavailable for this message. It was masked and sent as usual.
          </p>
        )}
        {latest?.status === "done" && !latest.risk_unavailable && latest.findings.length === 0 && (
          <p className="text-sm text-muted-foreground">Nothing notable.</p>
        )}
      </section>

      {earlier.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Earlier in this chat</h3>
          {earlier.map((f, i) => (
            <div key={i} className="flex items-start justify-between gap-2 text-sm">
              <span>{CATEGORY_LABELS[f.category]}</span>
              <SeverityBadge level={f.severity} />
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
