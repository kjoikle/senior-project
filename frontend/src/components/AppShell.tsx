import { Plus, ShieldCheck } from "lucide-react";
import { Link, Outlet } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { config } from "@/config";

export function AppShell() {
  return (
    <div className="flex h-dvh flex-col">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b bg-card px-4">
        <Link to="/" className="flex items-center gap-2 font-semibold">
          <ShieldCheck className="size-5" /> Privacy Layer
        </Link>
        {config.apiMode === "mock" && (
          <span
            className="rounded-md border border-dashed px-1.5 py-0.5 text-xs text-muted-foreground"
            title="Static data: the masked text and replies are canned and won't match what you type."
          >
            mock data
          </span>
        )}
        <div className="ml-auto">
          <Button asChild variant="outline" size="sm">
            <Link to="/">
              <Plus /> New chat
            </Link>
          </Button>
        </div>
      </header>
      <main className="min-h-0 flex-1">
        <Outlet />
      </main>
    </div>
  );
}

export function CenteredMessage({ children }: { children: React.ReactNode }) {
  return <div className="flex h-full items-center justify-center p-6 text-center text-sm text-muted-foreground">{children}</div>;
}
