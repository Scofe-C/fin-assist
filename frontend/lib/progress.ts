/**
 * A turn's progress events, reduced to the three fixed steps section 9 asks for.
 *
 * ## The defect this replaces
 *
 * `ProgressTrail` rendered one line per event with the tool's name interpolated into
 * it -- `calling get_quotes`, `get_positions answered`. FRONTEND_BRIEF.md section 9 and
 * the CLAUDE.md frontend section both forbid that by name: **tool names must never reach
 * the UI.** It shipped in Unit 7b-1 and was recorded as a known violation deferred to
 * "the Ask panel unit", which this is.
 *
 * The wire is not the problem and does not change. `api/v1/chat._progress_json` puts
 * `tool` on the event because the SSE vocabulary is a contract and a client may want it
 * for a diagnostic; what section 9 governs is what a reader is shown.
 *
 * ## Why three fixed steps rather than a shorter log
 *
 * A growing list of lines is a progress bar that jumps: the panel gets taller with every
 * round, and at rail width that pushes the question off screen. Three known steps have a
 * fixed height from the first paint, so nothing reflows -- and they say the one thing
 * worth saying, which is that figures were fetched and then checked. That is the
 * reproducibility story made visible, and it is the reason progress streams at all while
 * the prose does not.
 *
 * ## Pure, and here rather than in the component
 *
 * `vitest.config.ts` is node-only, so a decision written as JSX cannot be tested. Unit 12
 * paid for that lesson: the `missing`-versus-`unavailable` collapse the brief forbids by
 * name shipped as three lines of JSX with 67 tests green, because every rendering had a
 * test and their composition did not. The mapping from events to steps is the whole logic
 * here, so it lives where a test can reach it.
 */

import type { TurnProgress } from "../components/chat/ProgressTrail";

/** The three steps, in order. Message keys are `chat.step.<key>`. */
export const STEP_KEYS = ["reading", "checking", "answered"] as const;

export type StepKey = (typeof STEP_KEYS)[number];

/**
 * `pending` has not started, `active` is happening now, `done` finished.
 *
 * There is deliberately no `failed`. A tool that errors is fed back to the model and
 * retried, so a failure mid-turn is not a failure of the turn -- showing one would
 * report a problem to a reader who has nothing to do about it and whose answer is very
 * likely still coming. A turn that genuinely fails resolves to an error state that the
 * panel owns, not to a struck-through step.
 */
export type StepState = "pending" | "active" | "done";

export type Step = { key: StepKey; state: StepState };

/**
 * Which of the three steps the turn has reached.
 *
 * `settled` is whether the answer has arrived, which the event stream cannot say on its
 * own: the last event before an answer is `verifying`, and a turn sitting at `verifying`
 * forever looks identical to one that finished. The caller knows, so it tells us --
 * rather than this module guessing from an event that means something else.
 */
export function steps(events: readonly TurnProgress[], settled: boolean): Step[] {
  const reached = furthest(events, settled);
  return STEP_KEYS.map((key, index) => ({
    key,
    state: index < reached ? "done" : index === reached ? "active" : "pending",
  }));
}

/** The index of the step in progress, or `STEP_KEYS.length` once everything is done. */
function furthest(events: readonly TurnProgress[], settled: boolean): number {
  if (settled) return STEP_KEYS.length;
  // Reduced over every event rather than read off the last one. Events are additive and
  // a new kind is allowed to appear anywhere, so keying off "the most recent" would let
  // one unrecognised trailing event walk the display backwards.
  let index = 0;
  for (const event of events) {
    index = Math.max(index, stepOf(event.kind));
  }
  return index;
}

/**
 * Which step an event kind belongs to.
 *
 * `compacting` is deliberately part of *reading* rather than a step of its own. It is an
 * internal memory operation with no meaning to a reader, and section 9's three steps are
 * a promise about what the turn is doing on the reader's behalf, not a trace of the
 * runtime. An unknown kind maps to `reading` for the same reason a truncated log line is
 * kept: the vocabulary is additive by contract, so a client from before a kind existed
 * must degrade to the earliest honest answer rather than skipping ahead.
 */
function stepOf(kind: string): number {
  if (kind === "verifying") return 1;
  return 0;
}
