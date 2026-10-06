import { Link } from "react-router-dom";

import type { TurnView } from "@/api";
import { FindingCard } from "@/components/findings/FindingCard";
import { LEVELS } from "@/components/findings/SeverityBadge";

export function FindingsList({ conversationId, turns }: { conversationId: string; turns: TurnView[] }) {
  const all = turns.flatMap((turn, i) => turn.findings.map((finding) => ({ finding, turn, n: i + 1 })));

  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">Findings</h2>
      {all.length === 0 && <p className="text-sm text-muted-foreground">No findings yet.</p>}
      {LEVELS.map((level) => {
        const group = all.filter((x) => x.finding.severity === level);
        if (!group.length) return null;
        return (
          <div key={level} className="flex flex-col gap-2">
            <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{level}</h3>
            <div className="grid gap-2 sm:grid-cols-2">
              {group.map(({ finding, turn, n }, i) => (
                <FindingCard
                  key={i}
                  finding={finding}
                  footer={
                    <Link className="text-muted-foreground underline underline-offset-2 hover:text-foreground" to={`/c/${conversationId}#turn-${turn.id}`}>
                      Message {n}
                    </Link>
                  }
                />
              ))}
            </div>
          </div>
        );
      })}
    </section>
  );
}
