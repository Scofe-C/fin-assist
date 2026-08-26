"use client";

import type { Translate } from "../../lib/i18n";
import { type StepState, steps } from "../../lib/progress";

export type TurnProgress = {
  kind: string;
  run_id: number | null;
  // The thread, on every frame rather than only on `run_started`, because
  // `api/v1/chat._progress_json` puts it on every frame -- a client reading it off
  // whichever event arrives first then needs no rule about which kind carries it.
  conversation_id: number | null;
  seq: number | null;
  tool: string | null;
  ok: boolean | null;
};

/**
 * What the turn is doing, as section 9's three fixed steps.
 *
 * This is what streams instead of the prose. Verification runs on a complete answer, so
 * text rendered as it arrives is text a reader has already believed -- and the process is
 * worth showing on its own, because seeing that figures were fetched and then checked is
 * how a reader learns the numbers came from somewhere rather than from the model.
 *
 * ## It used to render tool names, which section 9 forbids by name
 *
 * The first version printed one line per event with the tool interpolated in --
 * `calling get_quotes`. Both the brief and the CLAUDE.md frontend section say tool names
 * must never reach the UI, and it shipped in Unit 7b-1 as a recorded violation deferred
 * to this unit. The wire is unchanged: `_progress_json` still carries `tool`, because the
 * SSE vocabulary is a contract. What changed is what a reader is shown.
 *
 * The mapping lives in `lib/progress.ts`, not here, because `vitest.config.ts` is
 * node-only and a decision written as JSX is a decision no test can reach. That is the
 * Unit 12 lesson, which cost a shipped collapse the brief forbids by name.
 *
 * ## Fixed height from the first paint
 *
 * Three known rows rather than a growing list, so nothing reflows as rounds complete. At
 * rail width a list that grows pushes the question off screen, and a progress display
 * that moves the thing you were reading is worse than none.
 */
export function ProgressTrail({
  events,
  settled = false,
  t,
}: {
  // `readonly` because nothing here mutates it and the caller holds it inside a
  // card: an array a component cannot write to is one the card can keep handing over.
  events: readonly TurnProgress[];
  /**
   * Whether the answer has arrived. The stream cannot say so on its own -- the last
   * event before an answer is `verifying`, and a turn stuck there looks identical to one
   * that finished.
   */
  settled?: boolean;
  t: Translate;
}) {
  if (events.length === 0) return null;

  return (
    <ol className="mono space-y-0.5 text-xs text-fg-muted">
      {steps(events, settled).map((step) => (
        <li key={step.key} className="flex gap-2">
          {/* State by glyph and ink weight, never by hue: colour is the direction of
              money, and a step of a turn is not money. */}
          <span aria-hidden="true" className="text-fg-subtle">
            {MARKERS[step.state]}
          </span>
          <span className={step.state === "pending" ? "text-fg-subtle" : undefined}>
            {t(`chat.step.${step.key}`)}
            {/* The accessible name carries the state, because the glyph is decoration
                and a screen reader would otherwise hear three identical lines. */}
            <span className="sr-only"> {t(`chat.step.state.${step.state}`)}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

const MARKERS: Record<StepState, string> = {
  pending: "-",
  active: ">",
  done: "+",
};
