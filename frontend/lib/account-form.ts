import type { components } from "./api-types";

/**
 * Every decision the account panel makes, as pure functions a node-only test can reach.
 *
 * `vitest.config.ts` is node-only on purpose, so a decision written inside JSX is a
 * decision with no possible test -- the rule `lib/txn-form.ts`, `lib/instrument-form.ts`
 * and `lib/reverse-form.ts` were all extracted under.
 *
 * ## Two outcome sets, and they are two rather than one
 *
 * Creating and closing are two actions with two vocabularies over one `outcome` string,
 * and they overlap in nothing. `already_exists` is a create's answer and
 * `already_inactive` is a closure's, and neither action can produce the other's -- so a
 * shared set would make this file pick between two sentences for one token. That is the
 * three-way split the preference work landed on (`WRITE_OUTCOMES`, `PROPOSAL_OUTCOMES`,
 * `DECISION_OUTCOMES`), applied to a second resource.
 *
 * Both are mirrored by hand for the reason every other one is: `openapi.json` types
 * `outcome` as a bare `string`, because it comes from a `TypedDict` whose field is `str`
 * and a Python tuple does not survive into JSON Schema. `tests/account-form.test.ts` pins
 * both against **both** message catalogues.
 *
 * ## `kinds` and `currencies` are **not** mirrored
 *
 * They travel on the wire from `GET /v1/accounts/all`, and the difference from the
 * outcome sets is the one `txn-form.ts` states: an outcome is a *response* value the page
 * needs copy for whether or not the server mentioned it -- including when the server
 * could not be reached, which is where `UNREACHABLE` comes from. A kind is an *offer*: if
 * the backend did not send it, the form must not present it.
 */

export type AccountRow = components["schemas"]["AccountRowOut"];
export type AccountPanel = components["schemas"]["AccountsOut"];
export type AccountWriteResult = components["schemas"]["AccountWriteOut"];

/** `services/accounts.CREATE_OUTCOMES`, mirrored. */
export const CREATE_OUTCOMES = [
  "created",
  "already_exists",
  "invalid_name",
  "unsupported_kind",
  "unsupported_currency",
] as const;

/**
 * `services/accounts.DEACTIVATE_OUTCOMES`, mirrored.
 *
 * `last_active_account` is the one that is a decision rather than a constraint: closing
 * the last open account would make every later transaction entry answer
 * `unknown_account`, so it is refused. The sentence has to say that, or a reader reads it
 * as a bug.
 */
export const DEACTIVATE_OUTCOMES = [
  "deactivated",
  "already_inactive",
  "unknown_account",
  "last_active_account",
] as const;

export type CreateOutcome = (typeof CREATE_OUTCOMES)[number];
export type DeactivateOutcome = (typeof DEACTIVATE_OUTCOMES)[number];

/**
 * What the panel says when the API did not answer at all.
 *
 * Not a member of either set, and deliberately not folded into them: the API refusing a
 * name is an answer and the API not answering is not, and only one of the two tells a
 * reader whether anything changed. Same split `txn-form.UNREACHABLE`,
 * `reverse-form.UNREACHABLE` and `settings-view.UNREACHABLE` all make.
 *
 * One constant for both actions, because "the request never got a status" is the same
 * fact whichever button produced it -- the sentence differs by namespace below.
 */
export const UNREACHABLE = "unreachable";

/**
 * The query parameters carrying each action's result back to `/holdings`.
 *
 * `added` and **not** `account`, which it was until a live run caught what that costs:
 * `?account=` is the **scope** parameter, so a create made from a scoped page set the
 * scope and then overwrote it with an outcome token. The reader landed on the combined
 * view -- every figure on the page silently about something else, which is the rule
 * `board.scopeHref` exists for and which the cross-block table states as "the redirect
 * carries the scope".
 *
 * `scopeFromParam` would have refused `account=created` as a scope, so nothing rendered
 * a wrong number; what was lost was the scope the reader had chosen. Two parameters that
 * share a name are one parameter, whatever the code calls them.
 */
export const CREATED_PARAM = "added";
export const CLOSED_PARAM = "closed";

/**
 * The message key for a create outcome, or the unreachable sentence.
 *
 * Unrecognised tokens fall back rather than rendering the raw token, so a backend outcome
 * this build has no copy for reads as "something happened that this page does not
 * understand" instead of as an English word in the middle of a Chinese page.
 */
export function createOutcomeKey(outcome: string): string {
  return (CREATE_OUTCOMES as readonly string[]).includes(outcome)
    ? `account.create.outcome.${outcome}`
    : `account.create.outcome.${UNREACHABLE}`;
}

/** The message key for a closure outcome, or the unreachable sentence. */
export function closeOutcomeKey(outcome: string): string {
  return (DEACTIVATE_OUTCOMES as readonly string[]).includes(outcome)
    ? `account.close.outcome.${outcome}`
    : `account.close.outcome.${UNREACHABLE}`;
}

/**
 * Whether a create outcome means a row was written.
 *
 * One producer, because two things ask: which sentence to render, and whether to keep the
 * form open. `already_exists` answers **false** -- nothing was appended, and a page
 * claiming otherwise would tell somebody they had two accounts.
 */
export function createdAccount(outcome: string): boolean {
  return outcome === "created";
}

/** Whether a closure outcome means an account changed state. */
export function closedAccount(outcome: string): boolean {
  return outcome === "deactivated";
}

/**
 * The label for one account kind.
 *
 * `account.kind.*` and not a reuse of anything: these four words name what an account is
 * for, and nothing else in the product has a vocabulary of custody types.
 */
export function kindKey(kind: string): string {
  return `account.kind.${kind}`;
}

/**
 * Whether this account can be closed, and it is a question about the whole list.
 *
 * Two reasons a row gets no control, and they are different: an already-closed account
 * has nothing to close, and the **last open** one is refused by the backend because
 * closing it would make every transaction entry fail. The second cannot be answered from
 * the row alone, which is why this takes the list -- the same shape `canReverse` has for
 * taking the pairing rather than the row.
 *
 * Drawing the button anyway and letting the backend refuse would be a press with a
 * sentence at the end of it; this is the mirror of `holding-view.canReverse` and follows
 * the same one-directional rule -- it decides what to *draw*, and
 * `services/accounts.deactivate` decides what to *accept*.
 */
export function canClose(row: AccountRow, all: readonly AccountRow[]): boolean {
  if (!row.is_active) return false;
  return all.filter((candidate) => candidate.is_active).length > 1;
}

/**
 * What a ledger row's account column says when the name is gone.
 *
 * `TxnTable` receives the **active** account list, so since Unit 43 a name can be
 * genuinely absent: the account was closed and its transactions stayed, which is exactly
 * what closing is supposed to do. The id is kept in the sentence rather than replaced,
 * because that column exists to tell two accounts apart and two closed ones would
 * otherwise read identically.
 *
 * There is deliberately no equivalent for the scope **switcher**, which the plan for this
 * unit expected to need one. `board.scopeFromParam` already resolves an id it cannot
 * match to `null`, so a bookmark carrying a closed account renders the combined view with
 * "All accounts" highlighted -- consistent, and documented there as a deliberate
 * tolerance. A chip for it would have been unreachable code.
 */
export const CLOSED_ROW_KEY = "account.scope.closed_id";
