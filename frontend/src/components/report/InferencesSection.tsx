import { LoaderCircle, Sparkles } from "lucide-react";

import type { Inference } from "@/api";
import { SeverityBadge } from "@/components/findings/SeverityBadge";
import { Button } from "@/components/ui/button";
import { useInferences } from "@/state/useInferences";

export function InferencesSection({ conversationId }: { conversationId: string }) {
  const { state, retry } = useInferences(conversationId);
  return (
    <section className="flex flex-col gap-3">
      <div>
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <Sparkles className="size-4" /> What could be inferred about you
        </h2>
        <p className="text-sm text-muted-foreground">
          A local model read the masked conversation, as the provider saw it, and guessed at things masking doesn't
          remove.
        </p>
      </div>
      {state.kind === "loading" && (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <LoaderCircle className="size-3.5 animate-spin" /> Analyzing the conversation…
        </p>
      )}
      {state.kind === "failed" && (
        <div className="flex items-center gap-3 text-sm text-muted-foreground">
          Risk analysis unavailable.
          <Button variant="outline" size="sm" onClick={retry}>
            Try again
          </Button>
        </div>
      )}
      {state.kind === "ready" && <InferenceGrid inferences={state.report.inferences} />}
    </section>
  );
}

function InferenceGrid({ inferences }: { inferences: Inference[] }) {
  return inferences.length === 0 ? (
    <p className="text-sm text-muted-foreground">No inferences yet.</p>
  ) : (
    <div className="grid gap-3 sm:grid-cols-2">
      {inferences.map((inf) => (
        <div key={inf.attribute} className="rounded-xl border bg-card p-4 text-sm">
          <div className="mb-1 flex items-center justify-between gap-2">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{inf.attribute}</span>
            <SeverityBadge level={inf.confidence}>{inf.confidence} confidence</SeverityBadge>
          </div>
          <p className="font-medium">{inf.value}</p>
          <p className="mt-1 text-muted-foreground">{inf.rationale}</p>
        </div>
      ))}
    </div>
  );
}
