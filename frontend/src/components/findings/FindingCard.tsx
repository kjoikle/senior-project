import type { Finding } from "@/api";
import { SeverityBadge } from "./SeverityBadge";

export const CATEGORY_LABELS: Record<Finding["category"], string> = {
  quasi_identifier: "Identifying detail",
  sensitive: "Sensitive information",
  missed_pii: "Missed personal info",
  routine_location: "Routine or location",
};

export function FindingCard({ finding, footer }: { finding: Finding; footer?: React.ReactNode }) {
  return (
    <div className="rounded-lg border bg-card p-3 text-sm">
      <div className="mb-1 flex items-center justify-between gap-2">
        <span className="font-medium">{CATEGORY_LABELS[finding.category]}</span>
        <SeverityBadge level={finding.severity} />
      </div>
      {finding.quote && (
        <blockquote className="mb-1 border-l-2 pl-2 font-mono text-xs text-foreground">“{finding.quote}”</blockquote>
      )}
      <p className="text-muted-foreground">{finding.description}</p>
      {finding.suggestion && (
        <p className="mt-1 text-xs">
          <span className="font-medium">Safer phrasing next time:</span> {finding.suggestion}
        </p>
      )}
      {footer && <div className="mt-2 text-xs">{footer}</div>}
    </div>
  );
}
