import type { Finding } from "@/api";
import { cn } from "@/lib/utils";

type Level = Finding["severity"];

const STYLES: Record<Level, string> = {
  low: "bg-sev-low text-sev-low-foreground",
  medium: "bg-sev-medium text-sev-medium-foreground",
  high: "bg-sev-high text-sev-high-foreground",
};

export const LEVELS: Level[] = ["high", "medium", "low"];

export function SeverityBadge({ level, className, children }: { level: Level; className?: string; children?: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center rounded-md px-1.5 py-0.5 text-xs font-medium capitalize", STYLES[level], className)}>
      {children ?? level}
    </span>
  );
}
