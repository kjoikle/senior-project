import { describe, expect, it } from "vitest";

import { chipState, entityLabel, toggleChoice, type MaskChoices } from "./maskChoice";

const none: MaskChoices = { keepClear: new Set(), maskAnyway: new Set() };
const topic = { spelling: "japan", suggested_clear: true };
const own = { spelling: "acme", suggested_clear: false };

describe("chipState", () => {
  it("follows the suggestion until the user chooses", () => {
    expect(chipState(topic, none)).toBe("auto-clear");
    expect(chipState(own, none)).toBe("masked");
  });

  it("puts the user's choice first", () => {
    expect(chipState(topic, { ...none, maskAnyway: new Set(["japan"]) })).toBe("masked");
    expect(chipState(own, { ...none, keepClear: new Set(["acme"]) })).toBe("user-clear");
    expect(chipState(topic, { ...none, keepClear: new Set(["japan"]) })).toBe("user-clear");
  });
});

describe("toggleChoice", () => {
  it.each([topic, own])("flips and flips back: %o", (span) => {
    const before = chipState(span, none);
    const once = toggleChoice(span, none);
    expect(chipState(span, once)).not.toBe(before);
    const twice = toggleChoice(span, once);
    expect(chipState(span, twice)).toBe(before);
    expect([...twice.keepClear, ...twice.maskAnyway]).toEqual([]);
  });

  it("masks a suggested span the user had kept clear in an earlier turn", () => {
    const next = toggleChoice(topic, { ...none, keepClear: new Set(["japan"]) });
    expect(chipState(topic, next)).toBe("masked");
  });
});

it("names entity types in plain language", () => {
  expect(entityLabel("NRP")).toBe("nationality or group");
  expect(entityLabel("SOME_NEW_TYPE")).toBe("some new type");
});
