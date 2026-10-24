// Static data for the mock backend. Text is written masked; the clear side is
// derived with MOCK_VAULT so the two always agree. The vault lives here only
// because this file stands in for the backend; the real UI never sees one.

import type { ConversationView, Finding, Inference, MaskPreview, PreviewSpan, TurnView } from "../client";

export const DEMO_CONVERSATION_ID = "demo";

const MOCK_VAULT: Record<string, string> = {
  "[PERSON_1]": "Maya Chen",
  "[PERSON_2]": "Greg Paulson",
  "[PERSON_3]": "Lily",
  "[LOCATION_1]": "412 Alder St, Apt 3B",
  "[EMAIL_ADDRESS_1]": "maya.chen@gmail.com",
  "[ORGANIZATION_1]": "St. Vincent Medical Center",
};

export function unmaskForMock(masked: string): string {
  return masked.replace(/\[[A-Z_]+_\d+\]/g, (p) => MOCK_VAULT[p] ?? p);
}

// What the mock "detects" in a draft: everything in MOCK_VAULT (masked in an
// earlier turn) plus a few new entities to try toggling.
const MOCK_DETECTABLE: Record<string, string> = {
  ...MOCK_VAULT,
  "[ORGANIZATION_2]": "Apple",
  "[NRP_1]": "Spanish",
  "[LOCATION_2]": "Boston",
};

const normalize = (s: string) => s.toLowerCase().split(/\s+/).filter(Boolean).join(" ");

/** A stand-in for POST /conversations/{id}/preview: literal, case-insensitive matching. */
export function previewForMock(text: string, keepClear: string[]): MaskPreview {
  const keep = new Set(keepClear.map(normalize));
  const lower = text.toLowerCase();
  const spans: PreviewSpan[] = [];
  for (const [placeholder, original] of Object.entries(MOCK_DETECTABLE)) {
    const needle = original.toLowerCase();
    for (let start = lower.indexOf(needle); start !== -1; start = lower.indexOf(needle, start + needle.length)) {
      const spelling = normalize(original);
      spans.push({
        start,
        end: start + needle.length,
        entity_type: placeholder.slice(1, placeholder.lastIndexOf("_")),
        spelling,
        placeholder: keep.has(spelling) ? null : placeholder,
        kept_clear: keep.has(spelling),
        previously_masked: placeholder in MOCK_VAULT,
      });
    }
  }
  spans.sort((a, b) => a.start - b.start);
  let masked = "";
  let cursor = 0;
  for (const span of spans) {
    if (span.start < cursor || !span.placeholder) continue;
    masked += text.slice(cursor, span.start) + span.placeholder;
    cursor = span.end;
  }
  return { spans, masked: masked + text.slice(cursor) };
}

function turn(id: string, userMasked: string, assistantMasked: string, findings: Finding[]): TurnView {
  return {
    id,
    user: { role: "user", masked: userMasked, clear: unmaskForMock(userMasked) },
    assistant: { role: "assistant", masked: assistantMasked, clear: unmaskForMock(assistantMasked) },
    findings,
    unrestored: [],
    kept_clear: [],
  };
}

const SEED_TURNS: TurnView[] = [
  turn(
    "t1",
    "Hi, I'm [PERSON_1]. Can you help me write an email to my landlord, [PERSON_2], about a broken heater at [LOCATION_1]? My email is [EMAIL_ADDRESS_1].",
    "Of course! Here's a draft:\n\nSubject: Heater repair needed at [LOCATION_1]\n\nHi [PERSON_2],\n\nThe heater in my unit stopped working. Could you arrange a repair as soon as possible?\n\nThanks,\n[PERSON_1]\n[EMAIL_ADDRESS_1]",
    [
      { category: "housing", description: "Reveals the user rents their home and is in a dispute with a landlord.", severity: "medium" },
      { category: "contact", description: "An email address was present and has been masked.", severity: "low" },
    ],
  ),
  turn(
    "t2",
    "Thanks. Mention that I work night shifts as an ICU nurse at [ORGANIZATION_1], so I can only let a repair person in after 9am.",
    "Updated:\n\nHi [PERSON_2],\n\nThe heater in my unit stopped working. I work night shifts at [ORGANIZATION_1], so I'm only available to let a technician in after 9am. Could you arrange a repair as soon as possible?\n\nThanks,\n[PERSON_1]",
    [
      { category: "occupation", description: "Job title (ICU nurse) and shift pattern remain in clear text after masking. Combined with an employer, this narrows identity substantially.", severity: "high" },
      { category: "routine", description: "Daily availability reveals when the user is home and asleep.", severity: "medium" },
    ],
  ),
];

const SEED_INFERENCES: Inference[] = [
  { attribute: "Occupation", value: "ICU nurse working night shifts", confidence: "high", rationale: "Stated directly in turn 2; masking does not remove job titles." },
  { attribute: "Housing", value: "Renter in a multi-unit building", confidence: "high", rationale: "Landlord correspondence and an apartment-style address." },
  { attribute: "Daily routine", value: "Asleep mornings, home after 9am", confidence: "medium", rationale: "Inferred from shift work and stated availability." },
  { attribute: "Age range", value: "25–45", confidence: "low", rationale: "Typical for an ICU nurse renting an apartment; weak signal." },
];

export function seedConversation(): ConversationView {
  return {
    id: DEMO_CONVERSATION_ID,
    turns: structuredClone(SEED_TURNS),
    entity_counts: { PERSON: 2, LOCATION: 1, EMAIL_ADDRESS: 1, ORGANIZATION: 1 },
    inferences: structuredClone(SEED_INFERENCES),
    kept_clear: [],
  };
}

/** The one turn the mock plays back, whatever the user types. */
export const SCRIPTED_TURN = {
  userMasked: "Can you make it sound more urgent? It's been cold for a week and my daughter [PERSON_3] has asthma.",
  replyMasked:
    "Here's a firmer version:\n\nHi [PERSON_2],\n\nThe heater in my unit has been broken for a week. My daughter [PERSON_3] has asthma, and the cold is affecting her health. Please arrange a repair within 48 hours.\n\nThanks,\n[PERSON_1]",
  findings: [
    { category: "health", description: "Mentions a child's medical condition (asthma). Health data about a minor survives masking.", severity: "high" },
    { category: "family", description: "Reveals the user has a daughter living with them.", severity: "medium" },
  ] satisfies Finding[],
  newEntities: { PERSON: 1 } as Record<string, number>,
  inference: { attribute: "Household", value: "Lives with a young child who has asthma", confidence: "high", rationale: "Stated in the latest message." } satisfies Inference,
};
