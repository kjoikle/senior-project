// Mirrors PLACEHOLDER_PATTERN in backend/privacy_layer/core/vault.py. Display
// only: the UI highlights placeholders, it never creates or resolves them.
const PLACEHOLDER = /(\[[A-Z_]+_\d+\])/g;

export type Segment = { text: string; placeholder: boolean };

export function splitPlaceholders(text: string): Segment[] {
  return text
    .split(PLACEHOLDER)
    .filter(Boolean)
    .map((part) => ({ text: part, placeholder: /^\[[A-Z_]+_\d+\]$/.test(part) }));
}
