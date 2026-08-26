import type { components } from "./api-types";

/**
 * What the correction control says happened, as pure functions a node-only test can reach.
 *
 * `vitest.config.ts` is node-only on purpose, so a decision written inside JSX is a decision
 * with no possible test -- the rule `lib/txn-form.ts`, `lib/settings-view.ts` and
 * `lib/proposals-view.ts` were all extracted under. This file is small because the control
 * itself is: one button, one id, and seven things that can come back.
 *
 * ## Why this is not part of `txn-form.ts`
 *
 * They are two closed sets over one wire field, and the reason they must not be merged is
 * that two of their members mean different things under the same word. `unsupported_kind`
 * refuses a kind somebody chose from a list of four; `unsupported_target_kind` refuses the
 * kind of a row that is already in the ledger and cannot be chosen at all. One sentence
 * cannot say both, and a shared set would make the page pick.
 *
 * That is the same three-way split the preference work landed on -- `WRITE_OUTCOMES`,
 * `PROPOSAL_OUTCOMES` and `DECISION_OUTCOMES`, three sets with three owners over one
 * `outcome` string.
 *
 * ## The set is mirrored by hand, like every other one
 *
 * `openapi.json` types `outcome` as a bare `string`: it comes from a `TypedDict` whose field
 * is `str`, and a Python tuple does not survive into JSON Schema. So
 * `services/ledger.REVERSE_OUTCOMES` is restated here and `tests/reverse-form.test.ts` pins
 * it against **both** message catalogues.
 */

export type ReverseResult = components["schemas"]["TxnWriteOut"];

/**
 * `services/ledger.REVERSE_OUTCOMES`, mirrored.
 *
 * Two successes and five refusals. `already_written` is the concurrent second press: the
 * `external_id` is `reverse:{id}`, so the row's identity is the row it corrects and a second
 * request cannot write a second correction. It is distinct from `already_reversed` on
 * purpose -- one says "you already did this", the other says "somebody already did this" --
 * even though a reader arriving at either has the same ledger in front of them.
 */
export const REVERSE_OUTCOMES = [
  "written",
  "already_written",
  "unknown_txn",
  "already_reversed",
  "reverses_a_reversal",
  "unsupported_target_kind",
  "oversells_position",
] as const;

export type ReverseOutcome = (typeof REVERSE_OUTCOMES)[number];

/**
 * What the page says when the API did not answer at all.
 *
 * Not one of the outcomes above, and deliberately not folded into them: the API reporting
 * "that would leave you short" is an answer, and the API not answering is not. Only one of
 * the two tells a reader whether pressing again is safe -- which here it is, because the
 * correction's `external_id` is derived from the row it corrects rather than generated per
 * press. Same split `txn-form.UNREACHABLE` and `settings-view.UNREACHABLE` make.
 */
export const UNREACHABLE = "unreachable";

/** The query parameter carrying what happened back to the holding page. */
export const REVERSED_PARAM = "reversed";

/**
 * The message key for what happened, or the unreachable sentence.
 *
 * Unrecognised tokens fall back to one message rather than rendering the raw token. A
 * backend outcome this build has no copy for then reads as "something happened that this
 * page does not understand", which is true, instead of as a word in English in the middle of
 * a Chinese page.
 */
export function outcomeKey(outcome: string): string {
  return (REVERSE_OUTCOMES as readonly string[]).includes(outcome)
    ? `reverse.outcome.${outcome}`
    : `reverse.outcome.${UNREACHABLE}`;
}

/**
 * Whether an outcome means a correction was appended.
 *
 * One producer, because two things ask: which sentence to render, and whether to tell the
 * reader the figures above have moved. `already_written` answers **false** -- the ledger
 * holds the correction, but nothing was appended by the press that produced this answer,
 * and a page claiming otherwise would be reporting a write that did not happen.
 */
export function wroteCorrection(outcome: string): boolean {
  return outcome === "written";
}

/**
 * Which outcome, if any, the URL is reporting.
 *
 * In the URL rather than in component state, for the reason the sort and the filter are: it
 * needs no client JavaScript and it survives the redirect a server action ends with. An
 * unknown value is returned rather than discarded, because `outcomeKey` already has a
 * sentence for one and a hand-edited URL is not worth a blank page.
 */
export function parseOutcome(
  params: Record<string, string | string[] | undefined>,
): string | null {
  const value = params[REVERSED_PARAM];
  const one = Array.isArray(value) ? value[0] : value;
  return one === undefined || one.length === 0 ? null : one;
}
