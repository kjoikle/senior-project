import { splitPlaceholders } from "@/lib/placeholders";

/** Masked text with each [ENTITY_N] placeholder highlighted. */
export function MaskedText({ text }: { text: string }) {
  return (
    <>
      {splitPlaceholders(text).map((seg, i) =>
        seg.placeholder ? (
          <mark key={i} className="rounded bg-placeholder px-1 font-mono text-[0.85em] text-placeholder-foreground">
            {seg.text}
          </mark>
        ) : (
          <span key={i}>{seg.text}</span>
        ),
      )}
    </>
  );
}
