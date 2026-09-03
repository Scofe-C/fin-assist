import type { components } from "./api-types";

/**
 * The address notifications go to, as the settings page renders it.
 *
 * ## It is not a preference, and this module exists to keep it from becoming one
 *
 * `settings-view.ts` is about tiers, attribution and what a prompt may say a user told
 * it. None of that applies here: an address is never inferred, has no provenance to
 * display, and reaches no prompt. Sharing that module would put a vocabulary of five
 * tiers next to a value that has none, and the first person to add a tier chip to this
 * card would be right to think it belonged.
 *
 * ## The outcome set is mirrored by hand, and that is not laziness
 *
 * `openapi.json` types `outcome` as a bare `string` -- it comes from a `TypedDict` whose
 * field is `str`, and a Python tuple does not survive into a JSON Schema. So
 * `services/user.CONTACT_OUTCOMES` is restated here and `tests/contact-view.test.ts` pins
 * it against **both** catalogues. A token with no phrase renders as itself, which reads
 * as deliberate rather than as a gap.
 */

export type Contact = components["schemas"]["ContactOut"];
export type ContactResult = components["schemas"]["ContactWriteOut"];

/** `services/user.CONTACT_OUTCOMES`, mirrored. */
export const CONTACT_OUTCOMES = ["updated", "unchanged", "invalid_email"] as const;

export type ContactOutcome = (typeof CONTACT_OUTCOMES)[number];

/**
 * The token the action writes when the API never answered.
 *
 * Deliberately **not** a member of `CONTACT_OUTCOMES`: that tuple mirrors what the API
 * can report, and this is the case where it reported nothing. `settings-view.UNREACHABLE`
 * makes the same distinction for the same reason, and the two are separate constants
 * because they end up in different query parameters and neither page should be able to
 * read the other's.
 */
export const UNREACHABLE = "unreachable";

/** The query parameter the redirect carries the outcome back in. */
export const SAVED_PARAM = "email";

/**
 * The sentence for a write's outcome.
 *
 * `unreachable` gets its own branch rather than falling through to the unrecognised one,
 * which is the distinction `settings-view.outcomeKey` draws: "the API returned an outcome
 * this build does not recognise" sends a reader to look at the backend, and "the API did
 * not answer" sends them to press the button again. Only one of those is what happened.
 *
 * The token arrives from the URL, so it is whatever a hand-edited address bar contains.
 */
export function contactOutcomeKey(outcome: string): string {
  if (outcome === UNREACHABLE) return "settings.contact.outcome.unreachable";
  return (CONTACT_OUTCOMES as readonly string[]).includes(outcome)
    ? `settings.contact.outcome.${outcome}`
    : "settings.contact.outcome.unrecognised";
}

/**
 * The outcome of the address write that redirected here, or `null`.
 *
 * One parameter rather than the two `savedFrom` needs, and the difference is worth
 * stating: a preference write has to say *which card* it was about, because there are
 * five of them and the sentence renders inside one. There is one address, so the key
 * would be a constant -- and a constant in a URL is a thing that can disagree with the
 * page that reads it.
 */
export function savedEmailFrom(
  params: Record<string, string | string[] | undefined>,
): string | null {
  const value = params[SAVED_PARAM];
  if (typeof value === "string" && value.length > 0) return value;
  return null;
}

/**
 * Whether an outcome means the stored address changed.
 *
 * `unchanged` answers **false**: it is the successful end of a resubmitted form, and
 * nothing was written by the press that produced it. The same distinction
 * `txn-form.wroteRow` draws between `written` and `already_written`, and for the same
 * reason -- a page that told a reader they had saved a new address when they had
 * re-posted the old one would be describing an event that did not happen.
 */
export function wroteAddress(outcome: string): boolean {
  return outcome === "updated";
}
