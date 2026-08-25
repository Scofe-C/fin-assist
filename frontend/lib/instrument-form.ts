import type { components } from "./api-types";

/**
 * Every decision the "add an instrument" form makes, as pure functions a test can reach.
 *
 * Same discipline as `lib/txn-form.ts` beside it, and the same reason: `vitest.config.ts`
 * is node-only, so a decision written inside JSX is a decision with no possible test. This
 * form has one decision the transaction form does not -- which asset classes and which
 * currencies a venue permits -- and it is exactly the kind that becomes a nested ternary
 * in a template.
 *
 * ## The venues come from the wire and the outcomes are mirrored
 *
 * The same split `txn-form.ts` draws, for the same reason. A venue is an **offer**: if the
 * backend did not send it, this build has no provider for it and the form must not present
 * it -- a mirrored list would keep offering XSHG after somebody removed AkShare's entry,
 * and the create would fail with a token the page has copy for, which reads like a bug
 * rather than like a market this build does not serve.
 *
 * An outcome is a **response** the page needs copy for whether or not the server mentioned
 * it, including when the server did not answer at all. So `CREATE_OUTCOMES` is restated
 * here and `tests/instrument-form.test.ts` pins it against **both** catalogues.
 */

export type Venue = components["schemas"]["VenueOut"];
export type Venues = components["schemas"]["VenuesOut"];
export type CreateResult = components["schemas"]["InstrumentWriteOut"];

/**
 * `services/instruments.CREATE_OUTCOMES`, mirrored.
 *
 * Two of the eight are worth reading twice. `already_exists` is not a failure -- the
 * instrument the caller asked for is there and its id comes back -- but it is also not a
 * create, and the page has to say which, because only one of them scheduled a history.
 * `feed_quota_exhausted` is the one a reader can act on: the same limit reached at
 * subscribe time takes the whole connection down, so meeting it here is the good outcome.
 */
export const CREATE_OUTCOMES = [
  "created",
  "already_exists",
  "unknown_venue",
  "wrong_asset_class",
  "wrong_currency",
  "feed_quota_exhausted",
  "symbol_taken_on_feed",
  "already_streamed",
] as const;

export type CreateOutcome = (typeof CREATE_OUTCOMES)[number];

/** What the page says when the API did not answer at all. Not one of the outcomes. */
export const UNREACHABLE = "unreachable";

/** The query parameter that carries which venue the form is filled for. */
export const VENUE_PARAM = "venue";

type SearchParams = Record<string, string | string[] | undefined>;

function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/**
 * Which venue the form is filled for, from the URL.
 *
 * The venue selector is a set of links rather than a `<select>` with an `onChange`, for
 * the reason the kind selector on the transaction form is: changing it changes which
 * asset classes and currencies are offered, and there is no client JavaScript to redraw
 * them. So the venue lives in the URL like everything else on this page.
 *
 * An absent or unrecognised value takes the **first offered** venue rather than a literal,
 * so this module has no opinion about what `XNAS` is.
 */
export function parseVenue(params: SearchParams, offered: readonly Venue[]): Venue | null {
  if (offered.length === 0) return null;
  const wanted = one(params[VENUE_PARAM]);
  return offered.find((venue) => venue.exchange === wanted) ?? offered[0];
}

/** Where a venue tab points: this venue, with the form open and the scope carried. */
export function venueHref(basePath: string, scope: number | null, exchange: string): string {
  const parts: string[] = [];
  if (scope !== null) parts.push(`account=${scope}`);
  parts.push("add=instrument");
  parts.push(`${VENUE_PARAM}=${encodeURIComponent(exchange)}`);
  return `${basePath}?${parts.join("&")}`;
}

/**
 * Whether a venue leaves the reader anything to choose.
 *
 * A US venue quotes in USD and carries equities and ETFs; `CRYPTO` quotes in two
 * currencies and carries one class. So one control is a real choice on one venue and a
 * fixed value on the other, and rendering a one-option control as a control is offering
 * something whose every activation does nothing -- the rule this repo applied to a table
 * row that linked nowhere and to the `1H` range.
 *
 * A single option is rendered as text plus a hidden field instead, which is also what
 * keeps the post shape identical between the two cases.
 */
export function isChoice(options: readonly string[]): boolean {
  return options.length > 1;
}

/** The message key for one asset class's label. */
export function assetClassKey(assetClass: string): string {
  return `instrument.add.class.${assetClass}`;
}

/**
 * The message key for what happened, or the unreachable sentence.
 *
 * Unrecognised tokens fall back to one message rather than rendering the raw token, so a
 * backend outcome this build has no copy for reads as "something this page does not
 * understand" instead of as an English word in the middle of a Chinese page.
 */
export function outcomeKey(outcome: string): string {
  return (CREATE_OUTCOMES as readonly string[]).includes(outcome)
    ? `instrument.add.outcome.${outcome}`
    : `instrument.add.outcome.${UNREACHABLE}`;
}

/**
 * Whether an outcome means a row was created.
 *
 * `already_exists` answers **false**, and that is the whole reason this is a function.
 * The instrument the reader asked for is there either way, so "did it work" is the wrong
 * question -- what differs is whether this press scheduled a history, and the page closes
 * the form on one and not on the other.
 */
export function createdRow(outcome: string): boolean {
  return outcome === "created";
}

/**
 * The caveat that has to be shown beside a successful create, or null.
 *
 * A tick alias does nothing until the streamer reconnects, because that process reads its
 * subscription list when it connects. Showing a new holding with no price and no
 * explanation would be reporting a defect the system does not have, so the backend says
 * `live_after_restart` on the response and the action carries it into the redirect.
 *
 * `null` for a bars-only instrument: there is no feed to wait for, and printing a caveat
 * about one would describe a state the instrument is not in.
 *
 * Takes the flag rather than the response, because by the time the page renders this the
 * response is gone -- the write is a POST-redirect-GET and what survives is the query
 * string. A function taking the DTO would be a function the page cannot call.
 */
export function pendingFeedKey(outcome: string, liveAfterRestart: boolean): string | null {
  if (!createdRow(outcome)) return null;
  return liveAfterRestart ? "instrument.add.pending_feed" : null;
}

/**
 * What to say about the history, or null when there is nothing to say.
 *
 * Three states and not two. A create schedules a backfill; an `already_exists` does not,
 * because the instrument it collided with has a history and a nightly poll of its own;
 * and a create whose enqueue was collapsed by a job already queued for that instrument is
 * a third, which reads as the second and is not it. `backfill_enqueued` is a separate
 * field from `instrument_id` for exactly this -- "an instrument exists" and "this call
 * scheduled its history" are different claims, and a page that inferred one from the
 * other would tell somebody a backfill was running when nothing was.
 */
export function backfillKey(outcome: string, enqueued: boolean): string | null {
  if (!createdRow(outcome)) return null;
  return enqueued ? "instrument.add.backfill_queued" : "instrument.add.backfill_absent";
}
