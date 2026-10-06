import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { CenteredMessage } from "@/components/AppShell";
import { FindingsList } from "@/components/report/FindingsList";
import { InferencesSection } from "@/components/report/InferencesSection";
import { SummaryHeader } from "@/components/report/SummaryHeader";
import { Separator } from "@/components/ui/separator";
import { useConversation } from "@/state/useConversation";

export function ReportPage() {
  const { id = "" } = useParams();
  const { cache, loadState } = useConversation(id);

  if (loadState === "loading") return <CenteredMessage>Loading…</CenteredMessage>;
  if (loadState !== "ready" || !cache.view) return <CenteredMessage>Couldn't load this conversation's report.</CenteredMessage>;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto flex max-w-4xl flex-col gap-8 px-4 py-6">
        <div>
          <Link to={`/c/${id}`} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
            <ArrowLeft className="size-4" /> Back to chat
          </Link>
          <h1 className="text-2xl font-semibold">Privacy report</h1>
          <p className="text-sm text-muted-foreground">What this conversation exposed to the model provider, after masking.</p>
        </div>
        <SummaryHeader turnCount={cache.turns.length} entityCounts={cache.view.entity_counts} findings={cache.turns.flatMap((t) => t.findings)} />
        <Separator />
        <InferencesSection inferences={cache.view.inferences} />
        <Separator />
        <FindingsList conversationId={id} turns={cache.turns} />
      </div>
    </div>
  );
}
