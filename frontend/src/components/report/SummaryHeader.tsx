import type { Finding } from "@/api";
import { LEVELS, SeverityBadge } from "@/components/findings/SeverityBadge";

export function SummaryHeader({
  turnCount,
  entityCounts,
  findings,
}: {
  turnCount: number;
  entityCounts: Record<string, number>;
  findings: Finding[];
}) {
  const entities = Object.entries(entityCounts).sort((a, b) => b[1] - a[1]);
  const masked = entities.reduce((n, [, c]) => n + c, 0);

  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <Stat value={turnCount} label="messages sent" />
      <Stat value={masked} label="entities masked">
        {entities.map(([type, n]) => (
          <span key={type} className="rounded bg-placeholder px-1.5 py-0.5 font-mono text-xs text-placeholder-foreground">
            {n} {type}
          </span>
        ))}
      </Stat>
      <Stat value={findings.length} label="findings">
        {LEVELS.map((l) => {
          const n = findings.filter((f) => f.severity === l).length;
          return n ? <SeverityBadge key={l} level={l}>{`${n} ${l}`}</SeverityBadge> : null;
        })}
      </Stat>
    </div>
  );
}

function Stat({ value, label, children }: { value: number; label: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border bg-card p-4">
      <div className="text-3xl font-semibold tabular-nums">{value}</div>
      <div className="text-sm text-muted-foreground">{label}</div>
      {children && <div className="mt-2 flex flex-wrap gap-1">{children}</div>}
    </div>
  );
}
