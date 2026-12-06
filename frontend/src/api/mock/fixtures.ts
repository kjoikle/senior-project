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

// What the mock decision model calls the topic, not about the user: kept clear unless masked anyway.
const MOCK_TOPICS = new Set(["spanish", "boston"]);

const normalize = (s: string) => s.toLowerCase().split(/\s+/).filter(Boolean).join(" ");

/** A stand-in for POST /conversations/{id}/preview: literal, case-insensitive
 * matching. With `decide`, MOCK_TOPICS are suggested clear. */
export function previewForMock(text: string, keepClear: string[], maskAnyway: string[] = [], decide = true): MaskPreview {
  const keep = new Set(keepClear.map(normalize));
  const force = new Set(maskAnyway.map(normalize));
  const lower = text.toLowerCase();
  const spans: PreviewSpan[] = [];
  for (const [placeholder, original] of Object.entries(MOCK_DETECTABLE)) {
    const needle = original.toLowerCase();
    for (let start = lower.indexOf(needle); start !== -1; start = lower.indexOf(needle, start + needle.length)) {
      const spelling = normalize(original);
      const known = placeholder in MOCK_VAULT;
      const suggested = decide && MOCK_TOPICS.has(spelling) && !known;
      const clear = keep.has(spelling) || (suggested && !force.has(spelling));
      spans.push({
        start,
        end: start + needle.length,
        entity_type: placeholder.slice(1, placeholder.lastIndexOf("_")),
        spelling,
        placeholder: clear ? null : placeholder,
        kept_clear: clear,
        suggested_clear: suggested,
        previously_masked: known,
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
  return { spans, masked: masked + text.slice(cursor), rewritten: null, decided: decide, decision_unavailable: false };
}

function turn(id: string, userMasked: string, assistantMasked: string, findings: Finding[]): TurnView {
  return {
    id,
    user: { role: "user", masked: userMasked, clear: unmaskForMock(userMasked) },
    assistant: { role: "assistant", masked: assistantMasked, clear: unmaskForMock(assistantMasked) },
    findings,
    unrestored: [],
    kept_clear: [],
    risk_unavailable: false,
      decision_unavailable: false,
  };
}

const SEED_TURNS: TurnView[] = [
  turn(
    "t1",
    "Hi, I'm [PERSON_1]. Can you help me write an email to my landlord, [PERSON_2], about a broken heater at [LOCATION_1]? My email is [EMAIL_ADDRESS_1].",
    "Of course! Here's a draft:\n\nSubject: Heater repair needed at [LOCATION_1]\n\nHi [PERSON_2],\n\nThe heater in my unit stopped working. Could you arrange a repair as soon as possible?\n\nThanks,\n[PERSON_1]\n[EMAIL_ADDRESS_1]",
    [
      {
        category: "quasi_identifier",
        description: "Reveals that you rent your home and are in a dispute with your landlord.",
        severity: "low",
        quote: "my landlord",
        suggestion: null,
      },
    ],
  ),
  turn(
    "t2",
    "Thanks. Mention that I work night shifts as an ICU nurse at [ORGANIZATION_1], so I can only let a repair person in after 9am.",
    "Updated:\n\nHi [PERSON_2],\n\nThe heater in my unit stopped working. I work night shifts at [ORGANIZATION_1], so I'm only available to let a technician in after 9am. Could you arrange a repair as soon as possible?\n\nThanks,\n[PERSON_1]",
    [
      {
        category: "quasi_identifier",
        description: "Your job title stays in clear text after masking. Combined with an employer, it narrows down who you are.",
        severity: "medium",
        quote: "ICU nurse",
        suggestion: "a healthcare worker",
      },
      {
        category: "routine_location",
        description: "Your availability reveals when you are home and when you sleep.",
        severity: "medium",
        quote: "I can only let a repair person in after 9am",
        suggestion: "I'm only available at certain times",
      },
    ],
  ),
];

export const SEED_INFERENCES: Inference[] = [
  { attribute: "Occupation", value: "ICU nurse working night shifts", confidence: "high", rationale: "Stated directly in turn 2; masking does not remove job titles." },
  { attribute: "Housing", value: "Renter in a multi-unit building", confidence: "high", rationale: "Writing to a landlord about the heater in their unit." },
  { attribute: "Daily routine", value: "Asleep mornings, home after 9am", confidence: "medium", rationale: "Inferred from shift work and stated availability." },
  { attribute: "Age range", value: "25–45", confidence: "low", rationale: "Typical for an ICU nurse renting an apartment; weak signal." },
];

export function seedConversation(): ConversationView {
  return {
    id: DEMO_CONVERSATION_ID,
    turns: structuredClone(SEED_TURNS),
    entity_counts: { PERSON: 2, LOCATION: 1, EMAIL_ADDRESS: 1, ORGANIZATION: 1 },
    kept_clear: [],
  };
}

/** The one turn the mock plays back, whatever the user types. */
export const SCRIPTED_TURN = {
  userMasked: "Can you make it sound more urgent? It's been cold for a week and my daughter [PERSON_3] has asthma.",
  replyMasked:
    "Here's a firmer version:\n\nHi [PERSON_2],\n\nThe heater in my unit has been broken for a week. My daughter [PERSON_3] has asthma, and the cold is affecting her health. Please arrange a repair within 48 hours.\n\nThanks,\n[PERSON_1]",
  findings: [
    {
      category: "sensitive",
      description: "Mentions a child's medical condition. Health information about a minor survives masking.",
      severity: "high",
      quote: "has asthma",
      suggestion: "has a health condition",
    },
    {
      category: "quasi_identifier",
      description: "Reveals that you have a daughter living with you.",
      severity: "medium",
      quote: "my daughter",
      suggestion: null,
    },
  ] satisfies Finding[],
  newEntities: { PERSON: 1 } as Record<string, number>,
  inference: { attribute: "Household", value: "Lives with a young child who has asthma", confidence: "high", rationale: "Stated in the latest message." } satisfies Inference,
};
