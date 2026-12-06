// How a preview chip reads and flips. The user's choices are two sets of
// normalized spellings: `keepClear` (send as is, committed for the conversation)
// and `maskAnyway` (mask although the local model suggested keeping it clear).
// The backend applies them the same way; this only decides what to show.

import type { PreviewSpan } from "@/api";

export type ChipState = "masked" | "auto-clear" | "user-clear";

export interface MaskChoices {
  keepClear: ReadonlySet<string>;
  maskAnyway: ReadonlySet<string>;
}

type ChipSpan = Pick<PreviewSpan, "spelling" | "suggested_clear">;

export function chipState(span: ChipSpan, { keepClear, maskAnyway }: MaskChoices): ChipState {
  if (keepClear.has(span.spelling)) return "user-clear";
  if (maskAnyway.has(span.spelling)) return "masked";
  return span.suggested_clear ? "auto-clear" : "masked";
}

/** The choices after clicking a chip: a masked chip becomes clear and a clear one masked. */
export function toggleChoice(span: ChipSpan, choices: MaskChoices): MaskChoices {
  const keepClear = new Set(choices.keepClear);
  const maskAnyway = new Set(choices.maskAnyway);
  if (chipState(span, choices) === "masked") {
    maskAnyway.delete(span.spelling);
    if (!span.suggested_clear) keepClear.add(span.spelling);
  } else {
    keepClear.delete(span.spelling);
    if (span.suggested_clear) maskAnyway.add(span.spelling);
  }
  return { keepClear, maskAnyway };
}

const ENTITY_LABELS: Record<string, string> = {
  PERSON: "person",
  LOCATION: "place",
  ORGANIZATION: "organization",
  NRP: "nationality or group",
  DATE_TIME: "date",
  EMAIL_ADDRESS: "email",
  PHONE_NUMBER: "phone number",
  URL: "web address",
  CREDIT_CARD: "card number",
  IBAN_CODE: "bank account",
  IP_ADDRESS: "IP address",
  US_SSN: "social security number",
  US_PASSPORT: "passport number",
  US_DRIVER_LICENSE: "driver's license",
  US_BANK_NUMBER: "bank account",
  MEDICAL_LICENSE: "license number",
};

/** A plain-language name for a detector entity type. */
export function entityLabel(entityType: string): string {
  return ENTITY_LABELS[entityType] ?? entityType.toLowerCase().replaceAll("_", " ");
}
