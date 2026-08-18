"use client";

import type { Translate } from "../../lib/i18n";

export type TurnProgress = {
  kind: string;
  run_id: number | null;
  seq: number | null;
  tool: string | null;
  ok: boolean | null;
};

/**
 * What the turn is doing, one line per step.
 *
 * This is what streams instead of the prose. Verification runs on a complete
 * answer, so text rendered as it arrives is text a reader has already believed --
 * and the process is worth showing on its own: seeing "calling get_quote" is how
 * a reader learns the number came from somewhere rather than from the model.
 *
 * An unknown `kind` renders its own name rather than being dropped. The event
 * vocabulary is additive by contract, so a client from before a new kind existed
 * has to degrade to something readable instead of a blank.
 */
export function ProgressTrail({ events, t }: { events: TurnProgress[]; t: Translate }) {
  if (events.length === 0) return null;

  return (
    <ol className="mono text-fg-muted space-y-0.5 text-xs">
      {events.map((event, index) => (
        <li key={`${event.kind}-${event.seq ?? index}-${index}`} className="flex gap-2">
          <span className="text-fg-subtle">{marker(event)}</span>
          <span className={event.ok === false ? "text-fg-stale" : undefined}>
            {label(event, t)}
          </span>
        </li>
      ))}
    </ol>
  );
}

function marker(event: TurnProgress): string {
  if (event.ok === false) return "x";
  if (event.ok === true) return "+";
  return ">";
}

function label(event: TurnProgress, t: Translate): string {
  const tool = event.tool ?? "";
  switch (event.kind) {
    case "run_started":
      return t("chat.progress.run_started");
    case "tool_call":
      return t("chat.progress.tool_call", { tool });
    case "tool_result":
      return event.ok === false
        ? t("chat.progress.tool_result_failed", { tool })
        : t("chat.progress.tool_result", { tool });
    case "verifying":
      return t("chat.progress.verifying");
    case "compacting":
      return t("chat.progress.compacting");
    default:
      return t("chat.progress.unknown", { kind: event.kind });
  }
}
