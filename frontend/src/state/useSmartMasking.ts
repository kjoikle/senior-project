import { useCallback, useEffect, useState } from "react";

import { client } from "@/api";

const STORAGE_KEY = "privacy-layer:smart-masking";

export interface SmartMasking {
  /** The backend has a decision model, so the switch applies. */
  available: boolean;
  /** The user's switch (kept on this machine). */
  enabled: boolean;
  setEnabled: (enabled: boolean) => void;
  /** What requests send as `decide`. */
  active: boolean;
}

function readStored(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) !== "off";
  } catch {
    return true;
  }
}

/** Whether a local model decides which detected spans are only the topic.
 * It's a large model, so the user can turn it off on a slower machine; then
 * everything detected is masked. A per-machine setting, on by default. */
export function useSmartMasking(): SmartMasking {
  const [available, setAvailable] = useState(false);
  const [enabled, setEnabledState] = useState(readStored);

  useEffect(() => {
    let cancelled = false;
    client
      .getSettings()
      .then((s) => !cancelled && setAvailable(s.decision_available))
      .catch(() => !cancelled && setAvailable(false));
    return () => {
      cancelled = true;
    };
  }, []);

  const setEnabled = useCallback((next: boolean) => {
    setEnabledState(next);
    try {
      localStorage.setItem(STORAGE_KEY, next ? "on" : "off");
    } catch {
      // Storage blocked: the choice lasts until reload.
    }
  }, []);

  return { available, enabled, setEnabled, active: available && enabled };
}
