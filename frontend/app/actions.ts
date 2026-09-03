"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { postAccount, postAccountClosure } from "../lib/server/accounts";
import { postAck, postRetire, postRule } from "../lib/server/alerts";
import { postInstrument } from "../lib/server/instruments";
import { postReversal, postTxn } from "../lib/server/ledger";
import { decideProposal, putPreference } from "../lib/server/preferences";
import { putEmail } from "../lib/server/user";

import {
  CLOSED_PARAM,
  CREATED_PARAM,
  UNREACHABLE as ACCOUNT_UNREACHABLE,
  createdAccount,
} from "../lib/account-form";
import { LOCALE_COOKIE } from "../lib/locale";
import { currentLocale } from "../lib/locale";
import {
  SAVED_PARAM,
  UNREACHABLE as CONTACT_UNREACHABLE,
} from "../lib/contact-view";
import { RAIL_COOKIE, storedRailWidth } from "../lib/rail-width";
import {
  PANEL_FIELD,
  isPanel,
  panelCookie,
  toggled,
} from "../lib/panels";
import { nextLocale, themeChoice } from "../lib/prefs";
import {
  VENUE_PARAM,
  UNREACHABLE as INSTRUMENT_UNREACHABLE,
  createdRow,
} from "../lib/instrument-form";
import { UNREACHABLE as PROPOSAL_UNREACHABLE } from "../lib/proposals-view";
import {
  REVERSED_PARAM,
  UNREACHABLE as REVERSE_UNREACHABLE,
} from "../lib/reverse-form";
import { UNREACHABLE } from "../lib/settings-view";
import { THEME_COOKIE, THEME_FIELD } from "../lib/theme";
import {
  ADD_PARAM,
  KIND_PARAM,
  UNREACHABLE as TXN_UNREACHABLE,
  fieldsFor,
  wroteRow,
} from "../lib/txn-form";

/**
 * The two preference cookies' only writers, and -- since Unit 18 -- the one action that
 * writes to the API rather than to a cookie.
 *
 * Server actions rather than a client component with `document.cookie`, and the
 * reason is the same one that put the `data-theme` attribute on the server: the
 * toggles are plain `<form>` submissions, so they work with no client JavaScript
 * at all and the next paint is already correct. A client toggle would have to
 * either flash the old palette or ship a blocking inline script.
 *
 * Note `lib/locale.ts` has read `LOCALE_COOKIE` since Unit 7b-1 and nothing has
 * ever written it -- the language switch existed in the catalogues and was
 * unreachable from the interface. This is its first writer.
 */

const ONE_YEAR = 60 * 60 * 24 * 365;

/**
 * `revalidatePath("/", "layout")` rather than the current path.
 *
 * Both preferences are read in `app/layout.tsx`, so every route's output depends
 * on them; revalidating only the page the form happened to sit on would leave the
 * other routes rendering the previous choice until something else invalidated
 * them. The toggle is not a per-page setting and must not behave like one.
 */
function refresh(): void {
  revalidatePath("/", "layout");
}

/**
 * Set the palette from a submitted choice, or clear it to follow the system.
 *
 * Takes `FormData` because a submit button's `name`/`value` lands there, which is what
 * keeps three explicit buttons working with **no client JavaScript** -- the same
 * property the cycling version had and the reason neither is a client component. It
 * replaced `cycleTheme`: with a button per state there is no cycle to advance.
 *
 * The decision is `themeChoice`, in `lib/prefs.ts`, so that it is testable. Anything in
 * this file imports `next/headers` and `vitest.config.ts` is node-only, so a branch
 * written here is a branch no test can reach -- and the branch that matters is the one
 * that **deletes** rather than writes.
 */
export async function setTheme(formData: FormData): Promise<void> {
  const store = await cookies();
  const submitted = formData.get(THEME_FIELD);
  const choice = themeChoice(typeof submitted === "string" ? submitted : null);
  if (choice === null) {
    // Following the system is the absence of a cookie, not a third value.
    store.delete(THEME_COOKIE);
  } else {
    store.set(THEME_COOKIE, choice, { path: "/", maxAge: ONE_YEAR, sameSite: "lax" });
  }
  refresh();
}

/**
 * Collapse or expand one rail, remembering it.
 *
 * Section 7 asks for both rails to collapse independently and remember their state. The
 * decision -- and in particular that expanding **deletes** the cookie rather than writing
 * `"expanded"` -- is `lib/panels.toggled`, where a test can reach it.
 *
 * An unknown panel name is ignored rather than raising. The value arrives from a form, so
 * a stray one is a bad request; changing nothing is the outcome that cannot corrupt a
 * preference the reader did express.
 */
export async function togglePanel(formData: FormData): Promise<void> {
  const submitted = formData.get(PANEL_FIELD);
  if (!isPanel(submitted)) return;

  const store = await cookies();
  const name = panelCookie(submitted);
  const next = toggled(store.get(name)?.value);
  if (next === null) {
    store.delete(name);
  } else {
    store.set(name, next, { path: "/", maxAge: ONE_YEAR, sameSite: "lax" });
  }
  refresh();
}

/**
 * Remember how wide the reader dragged the chat rail.
 *
 * Called directly from `RailResizer` rather than posted from a form, which is the one
 * cookie writer here that is not a `<form>`. A drag has no submit to enhance: the control
 * needs a pointer, so there is no no-JavaScript path being given up. What survives with
 * scripting off is the part that matters -- the width is read on the server and the rail
 * renders at it, because `app/layout.tsx` puts it in a custom property.
 *
 * `refresh()` for the same reason the other three do it, even though the island has
 * already moved the rail: without it the next client navigation could reuse a payload
 * rendered at the old width, and the server would stop being where the width comes from.
 * The value it re-renders is the one already on screen, so the reader sees nothing.
 *
 * The clamp is in `lib/rail-width.clampRailWidth` and applied again here, because this is
 * a server action and its argument arrives from the client -- the browser's copy of the
 * bounds is not a constraint on what can be posted.
 */
export async function setRailWidth(px: number): Promise<void> {
  const store = await cookies();
  const next = storedRailWidth(px);
  if (next === null) {
    store.delete(RAIL_COOKIE);
  } else {
    store.set(RAIL_COOKIE, next, { path: "/", maxAge: ONE_YEAR, sameSite: "lax" });
  }
  refresh();
}

export async function toggleLocale(): Promise<void> {
  const store = await cookies();
  store.set(LOCALE_COOKIE, nextLocale(await currentLocale()), {
    path: "/",
    maxAge: ONE_YEAR,
    sameSite: "lax",
  });
  refresh();
}


/**
 * Acknowledge one firing alert, then land back on the page that asked.
 *
 * ## Why this is a server action rather than a route handler
 *
 * `app/api/chat/` is the frontend's only route handler and its docstring says why: SSE has
 * to stream to the browser, so something must sit in the middle. Nothing here streams. A
 * form submission is the pattern this file already uses for both preference toggles, and it
 * brings the same property -- it works with **no client JavaScript**, and the next paint is
 * already correct because `revalidatePath` re-renders the server tree rather than leaving
 * the browser to reconcile.
 *
 * ## The three fields, and why none of them has a default
 *
 * An alert's identity is the (rule, instrument) pair: `alert_state` has no surrogate key,
 * because a rule carries no instrument and fans out over the T1 watchlist. A missing symbol
 * cannot mean "the portfolio-scoped one" -- that would make an absence carry a value, which
 * is the sentinel hazard this project has paid for in Python and in Lua. So a submission
 * missing either half changes nothing at all.
 *
 * `account` is carried because the redirect lands on a **filtered** view. Dropping it would
 * silently change what every figure on the page is about, which is the rule `board.scopeHref`
 * exists for -- and it is the one thing in this write path that no unit test can see.
 *
 * ## The outcome travels in the URL, not in a flash cookie
 *
 * The ack has four outcomes and three of them are not "done": already acknowledged, not
 * firing, and a rule that no longer exists. A redirect that said nothing would leave a reader
 * pressing a button that appears to do nothing, so `?ack=` carries the token and the page
 * renders the sentence for it. A cookie would work and would then have to be cleared, which
 * is a second write and a state that can be left behind.
 *
 * The token is passed through **unvalidated** on purpose: `ackOutcomeKey` falls back to one
 * sentence for anything it does not recognise, so a hand-edited URL produces a vague message
 * rather than a crash, and a new backend outcome shows up as unrecognised rather than as
 * silence.
 */
export async function acknowledgeAlert(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };
  const rule = one("rule");
  const symbol = one("symbol");
  const account = one("account");
  if (rule === null) return;
  // A form with no symbol is the portfolio-scoped ack, and it has to be told apart
  // from a form that lost its symbol. `scope` is submitted explicitly by the form
  // rather than inferred from the absence, so a truncated post is still refused --
  // the same rule `parseSelection` follows for the URL.
  const portfolio = one("scope") === "portfolio";
  if (symbol === null && !portfolio) return;

  const result = await postAck(rule, portfolio ? undefined : (symbol ?? undefined));
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  query.set("rule", rule);
  if (portfolio) {
    query.set("scope", "portfolio");
  } else if (symbol !== null) {
    query.set("symbol", symbol);
  }
  // `ok: false` is a transport failure rather than an outcome the API reported, and the two
  // must not read alike: the API answering "not firing" is an answer, and the API not
  // answering is not. `fetchJson`'s discriminated union exists for exactly this reason.
  query.set("ack", result.ok ? result.data.outcome : "unreachable");

  refresh();
  redirect(`/alerts?${query.toString()}`);
}


/**
 * Save one preference, then land back on `/settings` with the outcome.
 *
 * One action for all three control kinds rather than three, because the difference
 * between them is entirely in **how the new value is assembled** and not at all in
 * what happens next. Three actions would be three copies of the redirect, the scope
 * carry and the failure token.
 *
 * ## The list kind posts the list it is editing
 *
 * `exclusions` has no single field: adding is a text input and removing is a button
 * per tag, and both need the other entries to survive the round trip. So the form
 * carries the rendered list in hidden `current` fields and this composes the new one.
 *
 * That makes a stale page able to submit a stale list, and the trade is deliberate:
 * the alternative is a client island holding the array, which costs this page its
 * zero-JavaScript property for a race between one reader and themselves. The backend
 * is the arbiter in either case -- it normalises and deduplicates what arrives.
 *
 * ## Nothing here validates a value
 *
 * `domain/preferences.normalise` is the one place that decides what a preference may
 * hold, and a second copy in the frontend would be a second thing to change when a
 * vocabulary grows. A refusal comes back as `invalid_value` and the page renders the
 * sentence for it, which is the same shape the ack's four outcomes already use.
 */
export async function savePreference(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };
  const key = one("key");
  const kind = one("kind");
  if (key === null || kind === null) return;

  let value: string | string[] | null;
  if (kind === "list") {
    const current = formData
      .getAll("current")
      .filter((entry): entry is string => typeof entry === "string");
    const added = one("add");
    const removed = one("remove");
    if (added !== null) {
      value = [...current, added];
    } else if (removed !== null) {
      value = current.filter((entry) => entry !== removed);
    } else {
      // Neither button carried a value: an empty "add" box submitted. Changing
      // nothing is the outcome that cannot corrupt a preference somebody did
      // express, which is the rule `togglePanel` follows for an unknown panel.
      return;
    }
  } else if (kind === "text") {
    // Not `one`: an emptied textarea is the way somebody clears a goal, and reading
    // "" as "no field" would make that the one edit this form cannot make.
    const submitted = formData.get("value");
    value = typeof submitted === "string" ? submitted : null;
  } else {
    value = one("value");
    if (value === null) return;
  }

  const result = await putPreference(key, value);
  const account = one("account");
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  query.set("saved", key);
  // `ok: false` is a transport failure rather than an outcome the API reported, and
  // the two must not read alike: "that is not a valid value" is an answer, and "the
  // API did not answer" is not.
  query.set("outcome", result.ok ? result.data.outcome : UNREACHABLE);

  refresh();
  redirect(`/settings?${query.toString()}`);
}


/**
 * Save the address notifications go to, then land back on `/settings`.
 *
 * Its own action rather than a branch in `savePreference`, because an address is not a
 * preference: there is no key, no kind, no tier, and its outcome vocabulary is a
 * different closed set. Sharing the action would mean one redirect carrying two
 * unrelated `outcome` spellings, and a page that had to work out which one it was
 * reading.
 *
 * One parameter rather than `savePreference`'s two. That one has to name *which card*
 * the sentence belongs to, because there are five; there is one address, so a key in the
 * URL would be a constant -- and a constant in a URL can disagree with the page reading
 * it.
 *
 * **Nothing here validates the address.** `domain/contact.check_email` is the one place
 * that decides what may be stored, and a second copy in the frontend would be a second
 * thing to change -- and, worse, a stricter copy would refuse an address the backend
 * would have accepted, with no token to explain it. A refusal comes back as
 * `invalid_email` and the page renders the sentence for it.
 */
export async function saveEmail(formData: FormData): Promise<void> {
  const submitted = formData.get("email");
  // An empty box is not a way to clear an address: `email` is `NOT NULL` and a user with
  // no address is a user whose alerts go nowhere. Changing nothing is the outcome that
  // cannot break a delivery path somebody is relying on, which is the rule `togglePanel`
  // follows for an unknown panel -- and the backend would refuse it anyway.
  if (typeof submitted !== "string" || submitted.trim().length === 0) return;

  const result = await putEmail(submitted);
  const account = formData.get("account");
  const query = new URLSearchParams();
  if (typeof account === "string" && account.length > 0) query.set("account", account);
  // `ok: false` is a transport failure rather than an outcome the API reported, and the
  // two must not read alike: "that is not a valid address" is an answer, and "the API did
  // not answer" is not.
  query.set(SAVED_PARAM, result.ok ? result.data.outcome : CONTACT_UNREACHABLE);

  refresh();
  redirect(`/settings?${query.toString()}`);
}


/**
 * Answer one proposal card, then land back on the page it was on.
 *
 * ## The return path is rebuilt here, never posted
 *
 * The card renders on two surfaces -- the top of `/settings` and the end of a report
 * -- so the action has to know where to send the reader back. It takes a `surface`
 * token and a report id and **constructs** the path, rather than taking the path
 * itself: a redirect target read out of a form field is an open redirect, and the
 * fact that our own component only ever posts two values is not a property of what
 * arrives here.
 *
 * An unrecognised surface lands on `/settings`, which is the page that lists every
 * pending proposal. There is no case where the reader ends up somewhere with no card.
 *
 * ## Two buttons, and the third answer writes nothing
 *
 * Block 07 section 3.3 draws three controls. "Later" is not one of them here: it
 * writes nothing by design, the card reshows on the next render, and
 * `expire_stale_proposals` is the release valve -- so rendering it as a button would
 * put a control on the page whose activation does nothing, which `ARCHITECTURE.md`
 * section 8 says cannot be told from a broken one. The card says so in a sentence
 * instead, and the override is recorded in Block 07 section 4.
 *
 * ## The id is checked as digits and never parsed
 *
 * `board.scopeFromParam`'s argument: an opaque identifier that happens to be written
 * in digits, nothing arithmetic ever happens to it, and `parseInt` is banned outside
 * `lib/money.ts` for reasons that all apply to amounts. A non-numeric id is dropped
 * rather than sent, because the only thing that could produce one is a hand-built
 * request.
 */
export async function decideProposalAction(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };
  const id = one("id");
  const answer = one("answer");
  if (id === null || !/^[0-9]+$/.test(id)) return;
  if (answer !== "accept" && answer !== "decline") return;

  const result = await decideProposal(id, answer === "accept");

  const account = one("account");
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  query.set("decided", id);
  // Which preference the answer was about. The page renders the sentence only if this
  // names one it is showing, which is what stops a hand-built URL confirming a write
  // that never happened -- `?decided=999999&outcome=accepted` said "Saved." before it
  // travelled.
  if (result.ok && result.data.key !== null) query.set("key", result.data.key);
  // A transport failure is not an outcome the API reported, and the two must not read
  // alike -- `savePreference`'s rule, and the defect Unit 30b fixed on this page and
  // left standing one page over.
  query.set("outcome", result.ok ? result.data.outcome : PROPOSAL_UNREACHABLE);

  const report = one("report");
  const path =
    one("surface") === "report" && report !== null && /^[0-9]+$/.test(report)
      ? `/reports/${report}`
      : "/settings";

  refresh();
  redirect(`${path}?${query.toString()}`);
}


/**
 * Append one transaction, then land back on `/holdings` with what happened.
 *
 * ## The idempotency key is rendered, not generated here
 *
 * `external_id` arrives in a hidden field that the **server put there when it drew the
 * form**. Generating one in this action would make every submission a fresh write, so
 * a double-click, a refresh-and-resubmit or a retried POST would each append a
 * transaction -- on an append-only table with no delete. Because the id belongs to the
 * rendered form rather than to the press, re-posting the same form is a no-op by
 * construction and the API says `already_written` rather than succeeding twice.
 *
 * The id is passed through unvalidated except for being non-empty. It is opaque to
 * everything here; the API bounds its length and the unique index does the rest.
 *
 * ## Nothing here parses a number, and nothing here applies a sign
 *
 * Every amount goes to the API as the string it arrived as. `lib/money.ts` is the only
 * module in this frontend allowed a JS number, and a negation is arithmetic -- so a
 * `sell` posts an unsigned magnitude and `domain/ledger.signed_quantity` makes it
 * negative. That is not a division of labour for tidiness: the ledger's sign convention
 * is what the database's `sign_in` and `sign_out` CHECKs enforce, and a second copy of
 * it in a browser is a copy nothing tests.
 *
 * The two ids are checked as digits and **not parsed**, which is `decideProposalAction`'s
 * rule and `scopeFromParam`'s: an id is opaque, nothing arithmetic ever happens to it,
 * and `Number()` is a restricted global here for reasons that are not only about money.
 * They go over the wire as digit strings and the API converts once, at the point one
 * becomes a database parameter.
 *
 * ## Which fields are read depends on the kind, and the kind is submitted
 *
 * A split carries a ratio and no quantity; a buy carries the reverse. The action cannot
 * infer which from the fields present, for the reason `savePreference` gives: an absent
 * field and an empty one look identical in `FormData`. So the form submits its kind, and
 * unwanted fields are sent as `null` rather than as empty strings -- the API's pattern
 * refuses `""`, and a 422 on a field the reader was never shown is the worst kind.
 */
export async function addTransaction(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };
  const digits = (name: string): string | null => {
    const value = one(name);
    return value !== null && /^[0-9]+$/.test(value) ? value : null;
  };

  const accountId = digits("account_id");
  const instrumentId = digits("instrument_id");
  const kind = one("kind");
  const tradeDate = one("trade_date");
  const externalId = one("external_id");
  // A submission missing any of these is a truncated post rather than a choice, and
  // changing nothing is the outcome that cannot write a row nobody meant -- the rule
  // `acknowledgeAlert` and `togglePanel` both follow.
  if (accountId === null || instrumentId === null) return;
  if (kind === null || tradeDate === null || externalId === null) return;

  const fields = fieldsFor(kind);
  const result = await postTxn({
    account_id: accountId,
    instrument_id: instrumentId,
    kind,
    trade_date: tradeDate,
    // Zero rather than absent for a kind with no quantity: the field is non-optional on
    // the wire, and a split's quantity is a column nothing reads. `check_entry` does not
    // ask a split about it.
    quantity: fields.quantity ? (one("quantity") ?? "") : "0",
    price: fields.price ? one("price") : null,
    fee: fields.fee ? (one("fee") ?? "0") : "0",
    split_ratio: fields.ratio ? one("split_ratio") : null,
    external_id: externalId,
    note: one("note"),
  });

  const account = one("account");
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  // The form stays open on a refusal and closes on a write. A reader who mistyped a
  // price should find the form still there; one who succeeded should find the table.
  const wrote = result.ok && wroteRow(result.data.outcome);
  if (!wrote) {
    query.set(ADD_PARAM, "txn");
    query.set(KIND_PARAM, kind);
  }
  // A transport failure is not an outcome the API reported. "That is not a valid entry"
  // is an answer; "the API did not reply" is not, and only one of them tells somebody
  // whether pressing again is safe -- which here it is, because the id was rendered.
  query.set("wrote", result.ok ? result.data.outcome : TXN_UNREACHABLE);

  refresh();
  redirect(`/holdings?${query.toString()}`);
}


/**
 * Create one instrument, then land back on `/holdings` with what happened.
 *
 * ## No idempotency key, and that asymmetry with `addTransaction` is the point
 *
 * A transaction needs a rendered `external_id` because two identical trades are two
 * legitimate rows -- only the key can tell a repeated submission from a second purchase.
 * An instrument's identity **is** `(exchange, display_symbol)`, so the table is the
 * deduplication: a second press answers `already_exists` and names the id it collided
 * with. Adding a key here would be machinery guarding a property the schema already has.
 *
 * ## The symbol is upper-cased here and nothing else is normalised
 *
 * The column stores symbols uppercase and `resolve_symbols` matches case-insensitively
 * against that, so `tsla` typed into a form has to become `TSLA` somewhere. Here rather
 * than in the API, because the API's `display_symbol` pattern is uppercase-only and
 * lower-casing at the boundary would make the pattern unenforceable -- a rule that
 * silently rewrites its input is not a rule. So the browser sends what a person typed,
 * this normalises it once, and a symbol with a space in it is still a 422.
 *
 * ## `streamed` is a checkbox, and an absent checkbox is false
 *
 * That is HTML's own encoding and it is the one place a missing field legitimately means
 * something, rather than meaning a truncated post. The form renders it checked by
 * default, so the default travels as a submitted value and the absence only happens when
 * somebody unticked it.
 */
export async function addInstrument(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };

  const exchange = one("exchange");
  const symbol = one("display_symbol");
  const assetClass = one("asset_class");
  const currency = one("currency");
  // A submission missing any of these is a truncated post rather than a choice, and
  // changing nothing is the outcome that cannot create something nobody asked for.
  if (exchange === null || symbol === null) return;
  if (assetClass === null || currency === null) return;

  const result = await postInstrument({
    exchange,
    display_symbol: symbol.toUpperCase(),
    asset_class: assetClass,
    currency,
    name: one("name"),
    streamed: one("streamed") !== null,
  });

  const account = one("account");
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  // The form stays open on anything that is not a create, and it keeps the venue the
  // reader was on. A refusal about a currency should not also cost them their venue.
  if (!(result.ok && createdRow(result.data.outcome))) {
    query.set(ADD_PARAM, "instrument");
    query.set(VENUE_PARAM, exchange);
  }
  query.set("created", result.ok ? result.data.outcome : INSTRUMENT_UNREACHABLE);
  // Two more claims the page renders separately, because they are separately true: a
  // create that scheduled no history, and a create whose feed is not live until the
  // streamer reconnects. Carried as flags rather than inferred from the outcome, which
  // is the same rule `backfillKey` and `pendingFeedKey` are written under.
  if (result.ok && createdRow(result.data.outcome)) {
    if (!result.data.backfill_enqueued) query.set("nohistory", "1");
    if (result.data.live_after_restart) query.set("pending", "1");
  }

  refresh();
  redirect(`/holdings?${query.toString()}`);
}
/**
 * Correct one transaction, then land back on the holding page with what happened.
 *
 * ## One hidden field is the whole body, and the second one is the scope
 *
 * `txn_id` is what is being corrected; `symbol` and `account` exist only so the redirect can
 * rebuild the page the reader was on. The scope has to travel or the round trip silently
 * changes what every figure above the table is about -- the rule `board.scopeHref` exists
 * for and the same reason `acknowledgeAlert` carries it.
 *
 * The destination is **rebuilt from the symbol**, not posted as a path. A redirect target
 * taken from form data is a redirect somebody else can choose, which is the rule
 * `decideProposalAction` follows in rebuilding its target from a surface token.
 *
 * ## No idempotency key, and pressing twice is safe anyway
 *
 * `addTransaction` needs an `external_id` rendered with its form, because two identical
 * trades are two legitimate rows. A correction's identity is the row it corrects, so the API
 * derives `reverse:{txn_id}` and the second press comes back `already_reversed` -- an answer
 * rather than a second row. Nothing here has to survive the redirect for that to hold.
 *
 * ## The outcome travels in the URL, and a transport failure is not one of them
 *
 * "That would leave you short ten shares" is an answer the API gave; "the API did not reply"
 * is not, and only one of them tells a reader whether the ledger changed. Same split
 * `addTransaction` makes with `TXN_UNREACHABLE`.
 */
export async function reverseTransaction(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };

  const txnId = one("txn_id");
  const symbol = one("symbol");
  // A submission missing either is a truncated post rather than a choice, and changing
  // nothing is the outcome that cannot write a row nobody meant -- the rule
  // `acknowledgeAlert`, `addTransaction` and `togglePanel` all follow. The id is checked as
  // digits and never parsed: an id is opaque, and `Number()` is a restricted global here.
  if (txnId === null || symbol === null) return;
  if (!/^[0-9]+$/.test(txnId)) return;

  const result = await postReversal({ txn_id: txnId, note: one("note") });

  const query = new URLSearchParams();
  const account = one("account");
  if (account !== null) query.set("account", account);
  query.set(REVERSED_PARAM, result.ok ? result.data.outcome : REVERSE_UNREACHABLE);

  refresh();
  redirect(`/holdings/${encodeURIComponent(symbol)}?${query.toString()}`);
}
/**
 * Create one account, then land back on `/holdings` with what happened.
 *
 * ## No idempotency key, and the asymmetry with `addTransaction` is the point
 *
 * Two identical trades are two legitimate rows, so only a rendered key can tell a
 * repeated submission from a second purchase. An account's identity **is**
 * `(user_id, name)`, so the table is the deduplication and a second press answers
 * `already_exists` -- the same reasoning `addInstrument` follows.
 *
 * ## Nothing here normalises the name
 *
 * `domain/accounts.normalise_name` trims it, and the collision check compares the
 * trimmed form. Trimming here as well would be a second normalisation, and the whole
 * reason that one lives in `domain/` is that a comparison is only meaningful if both
 * sides went through the same one. A browser sends what somebody typed.
 *
 * ## The panel stays open on a refusal and closes on a create
 *
 * A reader whose name was taken should find the form still there with the list under it;
 * one who succeeded should find the switcher with a new scope in it.
 */
export async function addAccount(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };

  const name = one("name");
  const kind = one("kind");
  const currency = one("base_currency");
  // A submission missing any of these is a truncated post rather than a choice, and
  // changing nothing is the outcome that cannot write a row nobody meant -- the rule
  // `addTransaction`, `acknowledgeAlert` and `togglePanel` all follow.
  if (name === null || kind === null || currency === null) return;

  const result = await postAccount({ name, kind, base_currency: currency });

  const query = new URLSearchParams();
  const account = one("account");
  if (account !== null) query.set("account", account);
  const wrote = result.ok && createdAccount(result.data.outcome);
  if (!wrote) query.set(ADD_PARAM, "account");
  // A transport failure is not an outcome the API reported. "That name is taken" is an
  // answer; "the API did not reply" is not, and only one of them tells somebody whether
  // pressing again is safe -- which here it is, because the name is the identity.
  query.set(CREATED_PARAM, result.ok ? result.data.outcome : ACCOUNT_UNREACHABLE);

  refresh();
  redirect(`/holdings?${query.toString()}`);
}


/**
 * Close one account, then land back on `/holdings` with what happened.
 *
 * ## The id is checked as digits and never parsed
 *
 * An id is opaque, nothing arithmetic ever happens to it, and `Number()` is a restricted
 * global in this frontend for reasons that are not only about money. It goes into the
 * path as the digit string it arrived as, and the API converts once.
 *
 * ## The panel stays open either way
 *
 * Unlike a create, there is nothing to clear: the reader is looking at a list and the
 * thing they changed is in it. Closing the panel on success would hide the row that now
 * wears the closed token, which is the confirmation.
 *
 * ## What this does not offer
 *
 * No re-open, and no delete. A closed account keeps its name reserved, so re-opening is
 * the same decision as whether a closed name may be reused -- and that decision has not
 * been made. Deleting would take a `txn`'s `account_id` with it.
 */
export async function deactivateAccount(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };

  const accountId = one("account_id");
  if (accountId === null || !/^[0-9]+$/.test(accountId)) return;

  const result = await postAccountClosure(accountId);

  const query = new URLSearchParams();
  const account = one("account");
  if (account !== null) query.set("account", account);
  query.set(ADD_PARAM, "account");
  query.set(CLOSED_PARAM, result.ok ? result.data.outcome : ACCOUNT_UNREACHABLE);

  refresh();
  redirect(`/holdings?${query.toString()}`);
}

/**
 * Create one alert rule, then land back on `/alerts` with the outcome.
 *
 * The first write on this page that is not an acknowledgement, and it keeps that one's
 * shape: read the fields, refuse a truncated post by returning, post, and carry a token
 * back in the URL for a paired component to render as a sentence.
 *
 * **Nothing here validates the rule.** A threshold that is not a number, a reference this
 * build cannot read, an account belonging to somebody else -- every one of those is a
 * token from `services/alerts.RULE_CREATE_OUTCOMES`, decided where the closed set lives.
 * A check here would be a second copy that can disagree, and the one that matters is the
 * one at the write door.
 *
 * The two shapes post different fields, so the ones that do not apply arrive empty and
 * are sent as `null` rather than as `""`. An empty string is a value the API would have
 * to interpret, and `account_id` in particular means something specific when absent.
 *
 * On success the form closes and on a refusal it stays open, which is `addTransaction`'s
 * rule: a refusal that also cleared the panel would make somebody retype the whole rule
 * to fix one field.
 */
export async function createAlertRule(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.trim().length > 0 ? value.trim() : null;
  };
  const name = one("name");
  const type = one("type");
  const account = one("account");
  if (name === null || type === null) return;

  // Every field crosses as text, including the two that are numbers. The API declares
  // them as digit strings for that reason, so nothing here parses one -- `lib/money.ts`
  // is the only module in this frontend that may, and an id is not money but the rule is
  // about where parsing lives rather than about what is parsed.
  const result = await postRule({
    name,
    type,
    account_id: one("account_id"),
    ref: one("ref"),
    metric: one("metric"),
    comparator: one("comparator"),
    threshold: one("threshold") ?? "",
    sustain_seconds: one("sustain_seconds") ?? "0",
  });

  const outcome = result.ok ? result.data.outcome : "unreachable";
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  query.set("rule_outcome", outcome);
  // The panel stays open on anything that did not write, so the reader fixes one field
  // rather than retyping the rule.
  if (outcome !== "created") query.set("add", "rule");

  refresh();
  redirect(`/alerts?${query.toString()}`);
}

/**
 * Take one rule out of service.
 *
 * `retire` rather than delete, all the way down: `alert_event.rule_version` points at the
 * version that fired, so the rule stops being evaluated and stops being listed while
 * everything it has already done stays readable. The button says so.
 *
 * The redirect drops `?rule=` deliberately. A retired rule is not in the list any more, so
 * carrying the selection would land on a detail panel that answers `unknown_rule` -- a
 * refusal caused by the reader's own successful action, which reads as a failure.
 */
export async function retireAlertRule(formData: FormData): Promise<void> {
  const value = formData.get("rule");
  const rule = typeof value === "string" && value.length > 0 ? value : null;
  if (rule === null) return;
  const accountValue = formData.get("account");
  const account = typeof accountValue === "string" && accountValue.length > 0 ? accountValue : null;

  const result = await postRetire(rule);
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  query.set("rule_outcome", result.ok ? result.data.outcome : "unreachable");

  refresh();
  redirect(`/alerts?${query.toString()}`);
}
