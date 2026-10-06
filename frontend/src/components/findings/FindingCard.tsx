import type { Finding } from "@/api";
import { SeverityBadge } from "./SeverityBadge";

export function FindingCard({ finding, footer }: { finding: Finding; footer?: React.ReactNode }) {
  return (
    <div className="rounded-lg border bg-card p-3 text-sm">
      <div className="mb-1 flex items-center justify-between gap-2">
        <span className="font-medium capitalize">{finding.category}</span>
        <SeverityBadge level={finding.severity} />
      </div>
      <p className="text-muted-foreground">{finding.description}</p>
      {footer && <div className="mt-2 text-xs">{footer}</div>}
    </div>
  );
}
