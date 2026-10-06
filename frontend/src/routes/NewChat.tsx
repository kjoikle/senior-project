import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { client } from "@/api";
import { CenteredMessage } from "@/components/AppShell";

export function NewChat() {
  const navigate = useNavigate();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    client
      .createConversation()
      .then(({ id }) => !cancelled && navigate(`/c/${id}`, { replace: true }))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [navigate]);

  return <CenteredMessage>{failed ? "Couldn't reach the privacy layer backend." : "Starting a new chat…"}</CenteredMessage>;
}
