import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { client, type MaskPreview, type PreviewRequest } from "@/api";
import type { MaskChoices } from "@/lib/maskChoice";
import { DECIDE_DEBOUNCE_MS, PREVIEW_DEBOUNCE_MS, useMaskPreview } from "./useMaskPreview";

const result = (decided: boolean): MaskPreview => ({
  spans: [],
  masked: "",
  rewritten: null,
  decided,
  decision_unavailable: false,
});

const none: MaskChoices = { keepClear: new Set(), maskAnyway: new Set() };

function mockPreview() {
  return vi
    .spyOn(client, "previewMessage")
    .mockImplementation(async (_id: string, request: PreviewRequest) => result(request.decide ?? true));
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

it("previews only the draft typing paused on, with the current choices", async () => {
  const preview = mockPreview();
  const choices: MaskChoices = { keepClear: new Set(["apple"]), maskAnyway: new Set(["japan"]) };
  const { rerender, result: hook } = renderHook(({ text }) => useMaskPreview("c1", text, choices, false), {
    initialProps: { text: "Who" },
  });

  rerender({ text: "Who runs" });
  rerender({ text: "Who runs Apple?" });
  await act(() => vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS - 1));
  expect(preview).not.toHaveBeenCalled();
  expect(hook.current.pending).toBe(true);

  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(preview).toHaveBeenCalledTimes(1);
  expect(preview).toHaveBeenCalledWith(
    "c1",
    { text: "Who runs Apple?", keep_clear: ["apple"], mask_anyway: ["japan"], decide: false },
    expect.any(AbortSignal),
  );
  expect(hook.current).toMatchObject({ pending: false, deciding: false, error: false, previewText: "Who runs Apple?" });

  await act(() => vi.advanceTimersByTimeAsync(DECIDE_DEBOUNCE_MS));
  expect(preview).toHaveBeenCalledTimes(1); // decisions off: no second pass
});

it("shows the fast pass, then the decision model's preview", async () => {
  const preview = mockPreview();
  const { result: hook } = renderHook(() => useMaskPreview("c1", "I work at Acme", none, true));

  await act(() => vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS));
  expect(hook.current).toMatchObject({ deciding: true, pending: true });
  expect(hook.current.preview?.decided).toBe(false);

  await act(() => vi.advanceTimersByTimeAsync(DECIDE_DEBOUNCE_MS - PREVIEW_DEBOUNCE_MS));
  expect(preview.mock.calls.map(([, r]) => r.decide)).toEqual([false, true]);
  expect(hook.current).toMatchObject({ deciding: false, pending: false });
  expect(hook.current.preview?.decided).toBe(true);
});

it("a toggle on a decided draft skips the fast pass", async () => {
  const preview = mockPreview();
  const { rerender, result: hook } = renderHook(({ choices }) => useMaskPreview("c1", "Japan trip", choices, true), {
    initialProps: { choices: none },
  });
  await act(() => vi.advanceTimersByTimeAsync(DECIDE_DEBOUNCE_MS));
  preview.mockClear();

  rerender({ choices: { ...none, maskAnyway: new Set(["japan"]) } });
  await act(() => vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS));

  expect(preview.mock.calls.map(([, r]) => r.decide)).toEqual([true]);
  expect(hook.current.preview?.decided).toBe(true);
});

it("skips empty drafts", async () => {
  const preview = vi.spyOn(client, "previewMessage");
  renderHook(() => useMaskPreview("c1", "   ", none, true));

  await act(() => vi.advanceTimersByTimeAsync(DECIDE_DEBOUNCE_MS * 2));
  expect(preview).not.toHaveBeenCalled();
});
