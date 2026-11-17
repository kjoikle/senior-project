import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { client } from "@/api";
import { PREVIEW_DEBOUNCE_MS, useMaskPreview } from "./useMaskPreview";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

it("previews only the draft typing paused on, with the current keep_clear", async () => {
  const preview = vi.spyOn(client, "previewMessage").mockResolvedValue({ spans: [], masked: "", rewritten: null });
  const keep = new Set(["apple"]);
  const { rerender, result } = renderHook(({ text }) => useMaskPreview("c1", text, keep), {
    initialProps: { text: "Who" },
  });

  rerender({ text: "Who runs" });
  rerender({ text: "Who runs Apple?" });
  await act(() => vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS - 1));
  expect(preview).not.toHaveBeenCalled();
  expect(result.current.pending).toBe(true);

  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(preview).toHaveBeenCalledTimes(1);
  expect(preview).toHaveBeenCalledWith("c1", { text: "Who runs Apple?", keep_clear: ["apple"] }, expect.any(AbortSignal));
  expect(result.current).toMatchObject({ pending: false, error: false, previewText: "Who runs Apple?" });
});

it("skips empty drafts", async () => {
  const preview = vi.spyOn(client, "previewMessage");
  renderHook(() => useMaskPreview("c1", "   ", new Set()));

  await act(() => vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS * 2));
  expect(preview).not.toHaveBeenCalled();
});
