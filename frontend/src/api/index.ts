// The only place that names a ChatClient implementation.

import { config } from "@/config";
import type { ChatClient } from "./client";
import { HttpChatClient } from "./httpClient";
import { MockChatClient } from "./mockClient";

export const client: ChatClient =
  config.apiMode === "http"
    ? new HttpChatClient(config.apiBaseUrl)
    : new MockChatClient({ delayMs: config.mockDelayMs });

export * from "./client";
