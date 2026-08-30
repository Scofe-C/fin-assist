import type { components } from "./api-types";

/**
 * Every decision `/settings` makes, as pure functions a test can reach.
 *
 * `vitest.config.ts` is node-only, so a decision written inside JSX has no possible
 * test. This page has few decisions and one of them is the most consequential rendering
 * choice in the product: whether the assistant may call a stored value the user's own.
 *
 * ## The two closed sets are mirrored by hand, and that is not laziness
 *
 * `openapi.json` types `tier` and `outcome` as bare `string`, because both come from
 * a `TypedDict` whose field is `str` -- a Python `Final` tuple does not survive into
 * a JSON Schema. So the sets are restated here and `tests/settings-view.test.ts` pins
 * them against **both** message catalogues, which is exactly what
 * `lib/reports-view.ts` does for the two reason vocabularies and for the same reason:
 * a token with no phrase renders as itself, which reads as deliberate rather than as
 * a gap.
 *
 * `ARCHITECTURE.md` section 8 carries the row that says changing either set means
 * changing this file.
 */

export type Preference = components["schemas"]["PreferenceOut"];
export type Preferences = components["schemas"]["PreferencesOut"];
export type WriteResult = components["schemas"]["PreferenceWriteOut"];

/**
 * `domain/preferences.TIERS`, in the same order: strongest evidence first.
 *
 * The order is the argument the tuple encodes and it is worth keeping, even though
 * nothing sorts by it -- a reader meeting this list meets the reasoning.
 */
export const TIERS = [
  "form_active",
  "chat_stated",
  "chat_inferred",
  "default_seen",
  "default_unseen",
] as const;

export type Tier = (typeof TIERS)[number];

/**
 * `domain/preferences.ATTRIBUTABLE`, mirrored.
 *
 * The wire already carries `attributable` as a boolean, and a page **must** read
 * that rather than recomputing from the tier -- the classification is `domain/`'s
 * and a second implementation of it is a second thing that can be wrong about the
 * one rule this page exists for. This set is here so a test can assert the two
 * agree, not so a component can ask it.
 */
export const ATTRIBUTABLE: readonly Tier[] = [
  "form_active",
  "chat_stated",
  "chat_inferred",
];

/** `domain/preferences.WRITE_OUTCOMES`, mirrored. */
export const WRITE_OUTCOMES = [
  "updated",
  "unchanged",
  "invalid_value",
  "unknown_key",
] as const;

export function isTier(value: string): value is Tier {
  return (TIERS as readonly string[]).includes(value);
}

/**
 * The sentence for one tier.
 *
 * An unrecognised tier gets its own key rather than falling through to one of the
 * five. A backend that grew a sixth would otherwise be described by whichever
 * sentence happened to be the default, and on this page the default would be a claim
 * about provenance that nobody checked.
 */
export function tierKey(tier: string): string {
  return isTier(tier) ? `settings.tier.${tier}` : "settings.tier.unknown";
}

/**
 * The token `savePreference` writes when the API never answered.
 *
 * Exported so the action and this module spell it the same way. It is deliberately
 * **not** a member of `WRITE_OUTCOMES`: that tuple mirrors what the API can report,
 * and this is the case where it reported nothing.
 */
export const UNREACHABLE = "unreachable";

/**
 * The sentence for a write's outcome.
 *
 * The token arrives from the URL, so it is whatever a hand-edited address bar
 * contains. Unrecognised is one vague sentence rather than a crash -- and a new
 * backend outcome shows up as unrecognised rather than as silence, which is the
 * property `ackOutcomeKey` was written for.
 *
 * `unreachable` gets its own branch rather than falling through to it, and that is
 * the one place this function deliberately differs from `ackOutcomeKey`. "The API
 * returned an outcome this build does not recognise" sends a reader to look at the
 * backend; "the API did not answer" sends them to press the button again, and only
 * one of those is what happened.
 */
export function outcomeKey(outcome: string): string {
  if (outcome === UNREACHABLE) return "settings.outcome.unreachable";
  return (WRITE_OUTCOMES as readonly string[]).includes(outcome)
    ? `settings.outcome.${outcome}`
    : "settings.outcome.unrecognised";
}

/** The label for one member of a closed vocabulary. */
export function choiceKey(prefKey: string, value: string): string {
  return `settings.value.${prefKey}.${value}`;
}

/** The label for one preference key. */
export function labelKey(prefKey: string): string {
  return `settings.key.${prefKey}`;
}

/** The one-line explanation under a card's heading. */
export function helpKey(prefKey: string): string {
  return `settings.help.${prefKey}`;
}

/**
 * The exclusions currently stored, as a list of strings.
 *
 * `value` is `string | string[] | null` on the wire, because one endpoint serves
 * three shapes of preference. A component that indexed it directly would be reading
 * a union, and the branch it forgot would be the one that renders a nine-character
 * `goals` string as nine tags.
 */
export function asList(pref: Preference): string[] {
  return Array.isArray(pref.value) ? pref.value : [];
}

/**
 * The text of a free-text preference, or `null`.
 *
 * `null` and `""` are the same thing here **on the way in** and different on the way
 * out: the backend stores an empty submission as null, and the page renders null as
 * "none set" rather than as a blank line. This returns null for both so a caller
 * cannot render an empty string as if it were a value.
 */
export function asText(pref: Preference): string | null {
  return typeof pref.value === "string" && pref.value.length > 0 ? pref.value : null;
}

/** The selected member of a closed vocabulary, or `null` if the value is not one. */
export function asChoice(pref: Preference): string | null {
  return typeof pref.value === "string" && pref.choices.includes(pref.value)
    ? pref.value
    : null;
}

/**
 * A numeric preference, as the string its input renders.
 *
 * A string and not a number, and that is not a formality here. `lib/money.ts` is the
 * only module allowed to hold a JS number, and the rule's reason -- one place decides
 * how a figure is written -- applies to a control's `value` as much as to a cell.
 * Reading the wire's integer and handing it straight to `String` keeps every other
 * module free of the question.
 *
 * `null` for anything that is not a number, which includes the string a retired
 * vocabulary left behind. A `<input type="number" value="moderate">` renders empty and
 * silently posts nothing, so a card would look like a preference nobody has set --
 * this makes that state the caller's to notice rather than the browser's to hide.
 */
export function asNumber(pref: Preference): string | null {
  return typeof pref.value === "number" ? String(pref.value) : null;
}

/**
 * The bounds a numeric input carries, both of them or neither.
 *
 * The backend sends `min_value` and `max_value` beside the value for the reason it
 * sends the length caps: a figure hard-coded here truncates at the old number the day
 * the real one moves, and says nothing. Null on both is what every non-numeric key
 * gets, so a caller asks this rather than reading two fields and deciding.
 */
export function numberBounds(pref: Preference): { min: number; max: number } | null {
  const { min_value: min, max_value: max } = pref;
  return typeof min === "number" && typeof max === "number" ? { min, max } : null;
}

export type Saved = { key: string; outcome: string };

/**
 * The outcome of the write that redirected here, from the query string.
 *
 * Both halves are required. `?outcome=` with no key names no card, and `?saved=`
 * with no outcome would have to mean "it worked", which is an absence carrying a
 * value -- the sentinel hazard this project has paid for in Python and in Lua.
 */
export function savedFrom(
  params: Record<string, string | string[] | undefined>,
): Saved | null {
  const one = (name: string): string | null => {
    const value = params[name];
    if (typeof value === "string" && value.length > 0) return value;
    return null;
  };
  const key = one("saved");
  const outcome = one("outcome");
  return key !== null && outcome !== null ? { key, outcome } : null;
}
