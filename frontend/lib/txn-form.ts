import type { components } from "./api-types";

/**
 * Every decision the transaction form makes, as pure functions a test can reach:
 * `vitest.config.ts` is node-only, so a decision written inside JSX has no possible test.
 * This form has the most of them, because four transaction kinds are four different sets
 * of fields and "which inputs does this kind need" is what ends up as a chain of `&&` in
 * a template.
 *
 * ## The outcome set is mirrored by hand, and that is not laziness
 *
 * `openapi.json` types `outcome` as a bare `string`: it comes from a `TypedDict` whose
 * field is `str`, and a Python tuple does not survive into a JSON Schema. So
 * `services/ledger.WRITE_OUTCOMES` is restated here and `tests/txn-form.test.ts` pins it
 * against **both** message catalogues. A token with no phrase renders as itself, which
 * reads as deliberate rather than as a gap.
 *
 * ## The kinds are **not** mirrored
 *
 * `kinds` travels on the wire from `GET /v1/instruments`, and the difference from the
 * outcome set is worth stating because it looks inconsistent. An outcome is a *response*
 * value that a page needs copy for whether or not the server mentioned it -- including
 * when the server could not be reached at all, which is where `UNREACHABLE` comes from.
 * A kind is an *offer*: if the backend did not send it, the form must not present it.
 * Mirroring the offer would let this file keep rendering a control after
 * `FOLDABLE_KINDS` stopped folding it, and the form would go on working -- writing rows
 * that break the page it sits on.
 */

export type Instrument = components["schemas"]["InstrumentOut"];
export type Catalogue = components["schemas"]["InstrumentsOut"];
export type WriteResult = components["schemas"]["TxnWriteOut"];

/**
 * `services/ledger.WRITE_OUTCOMES`, mirrored.
 *
 * Two successes and eight refusals, and the first two are the pair that matters:
 * `written` and `already_written` are different things that happened, because the write
 * is idempotent and a replay is not a write. A page that rendered one sentence for both
 * would tell somebody who pressed twice that they had entered two transactions.
 */
export const WRITE_OUTCOMES = [
  "written",
  "already_written",
  "unsupported_kind",
  "invalid_quantity",
  "missing_price",
  "missing_ratio",
  "invalid_ratio",
  "unknown_instrument",
  "unknown_account",
  "future_trade_date",
] as const;

export type WriteOutcome = (typeof WRITE_OUTCOMES)[number];

/**
 * What the page says when the API did not answer at all.
 *
 * Not one of the outcomes above, and deliberately not folded into them: the API
 * reporting "a split needs a ratio" is an answer, and the API not answering is not.
 * Only one of the two tells a reader whether pressing the button again is safe. Same
 * split `settings-view.UNREACHABLE` and the ack's `unreachable` already make.
 */
export const UNREACHABLE = "unreachable";

/** The query parameter that says which form, if any, `/holdings` is showing. */
export const ADD_PARAM = "add";

/**
 * The forms `/holdings` can disclose.
 *
 * Three, and they are three rather than one form with a mode because they write different
 * tables under different rules -- a transaction needs a rendered idempotency key and the
 * other two do not, because `(exchange, display_symbol)` and `(user_id, name)` are
 * already identities. What they share is the disclosure, which is why the parameter lives
 * here rather than being duplicated in `instrument-form.ts` and `account-form.ts`.
 *
 * `account` is the odd one and earns its place: it is the only panel that is not purely a
 * form. An account can be **closed**, so the panel lists what exists beside the control
 * that adds to it -- which is the whole reason a mistaken closure has a way back.
 */
export const ADD_FORMS = ["txn", "instrument", "account"] as const;

export type AddForm = (typeof ADD_FORMS)[number];

type SearchParams = Record<string, string | string[] | undefined>;

function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/**
 * Which form the URL is asking for, or `null` for none.
 *
 * In the URL rather than in component state for the reason the sort and the filter are:
 * it needs no client JavaScript, it survives a redirect, and it is the only way the
 * server action can land the reader back on a page with the form still open. An unknown
 * value falls back to `null` rather than throwing -- `parseView`'s tolerance, for the
 * same reason: a hand-edited URL is not worth a page.
 */
export function parseAddForm(params: SearchParams): AddForm | null {
  const value = one(params[ADD_PARAM]);
  return (ADD_FORMS as readonly string[]).includes(value ?? "") ? (value as AddForm) : null;
}

/**
 * What the panel is called, which is not a constant because the panel holds three forms.
 *
 * Closed, it offers all three, so it is titled for none of them -- a panel headed "Add a
 * transaction" with an "add an instrument" link under it names one of its controls and
 * hides the others. Open, it takes the title of the form that is showing, because at
 * that point the heading is the only thing saying which of the three a reader is looking
 * at.
 *
 * Here rather than in the page for the reason everything else on this page is: the
 * decision is one line of JSX away from being untestable, and it was wrong for exactly
 * as long as it lived there.
 */
export function panelTitleKey(form: AddForm | null): string {
  if (form === "instrument") return "instrument.add.title";
  if (form === "account") return "account.add.title";
  if (form === "txn") return "txn.add.title";
  return "board.add.title";
}

/** Where the disclosure control points, carrying the scope. */
export function addHref(basePath: string, scope: number | null, form: AddForm | null): string {
  const parts: string[] = [];
  if (scope !== null) parts.push(`account=${scope}`);
  if (form !== null) parts.push(`${ADD_PARAM}=${form}`);
  return parts.length === 0 ? basePath : `${basePath}?${parts.join("&")}`;
}

/**
 * The label the control that opens a form wears.
 *
 * One mapping, because two things now name it: the panel's own row of buttons, and the
 * way out of a form that cannot be drawn. Spelling `` `${form}.add.open` `` at each call
 * site would be a template literal inside JSX, which is a decision `vitest.config.ts`
 * cannot reach -- and the failure it hides is silent, since a key with no catalogue entry
 * renders as itself and reads as a deliberate abbreviation.
 *
 * Deliberately the **same words** as the button on the closed panel, rather than a
 * second phrasing of the same offer. A reader who has already seen "Add an instrument"
 * and then meets "create a new instrument" has to work out whether those are one control
 * or two.
 */
export function addOpenKey(form: AddForm): string {
  return `${form}.add.open`;
}

/**
 * What the panel says when the transaction form cannot be drawn, and where it points.
 *
 * `null` means it can be drawn. Everything else is a dead end, and a dead end has to name
 * its own way out.
 *
 * ## Three answers, because there are three situations
 *
 * This was one sentence -- "There are no instruments or no accounts to enter a
 * transaction against" -- which is the shape this codebase refuses everywhere else: a
 * refusal is not one answer. It collapsed two independent causes into an `or` a reader
 * cannot resolve, and it named neither remedy, so the one control that would have fixed
 * either was not on the page at the moment it was needed.
 *
 * The two counts stay separate in the signature for the same reason. A boolean argument
 * -- "can this draw" -- would be the merge that produced the single sentence, taken one
 * step earlier where no test could see it.
 *
 * The empty-instrument case is not hypothetical the way the both-empty case is: accounts
 * and instruments are both seeded, but an instrument catalogue that fails to load is
 * handled a layer up (`txn.add.catalogue_unreachable`), and **an empty list is not an
 * unreachable one**. This branch is what an empty list gets, and it must not borrow the
 * unreachable sentence, which would send somebody to check a network that was fine.
 */
export type NothingToEnter = {
  messageKey: string;
  /** Which forms would fix it, in the order a reader should take them. */
  forms: readonly AddForm[];
};

export function nothingToEnter({
  instruments,
  accounts,
}: {
  instruments: number;
  accounts: number;
}): NothingToEnter | null {
  const noInstruments = instruments === 0;
  const noAccounts = accounts === 0;
  if (!noInstruments && !noAccounts) return null;
  if (noInstruments && noAccounts) {
    // Instrument first: it is the step the reader is more likely to be missing, and the
    // account form is the one the panel offers last.
    return { messageKey: "txn.add.nothing.both", forms: ["instrument", "account"] };
  }
  return noInstruments
    ? { messageKey: "txn.add.nothing.instruments", forms: ["instrument"] }
    : { messageKey: "txn.add.nothing.accounts", forms: ["account"] };
}

/**
 * Which inputs a kind needs, mirroring `domain/ledger.check_entry`.
 *
 * The mirror is one-directional and the backend is the arbiter: this decides what to
 * *draw*, and `check_entry` decides what to *accept*. Drawing a field the backend does
 * not need is clutter; not drawing one it does need is a form that cannot be submitted
 * successfully, which is why the table is stated once here rather than inferred at three
 * call sites.
 *
 * `split` is the odd one and the reason this is a table rather than a boolean. It needs
 * a ratio and **no** quantity: a split's `quantity` column is not a position delta, so a
 * quantity box on a split form would be a field whose value nothing reads.
 *
 * The two transfers take the same set as a purchase, and the interesting part is that
 * `price` is **required** for them. `need_px` does not ask for one, so the database would
 * take the row -- `check_entry` is what refuses it, because a transfer folded at no price
 * lands at an average cost of zero and reports the whole position as profit. Which is why
 * the label matters more here than the field does; see `priceLabelKey`.
 */
export type FieldSet = {
  quantity: boolean;
  price: boolean;
  fee: boolean;
  ratio: boolean;
};

const FIELDS: Record<string, FieldSet> = {
  buy: { quantity: true, price: true, fee: true, ratio: false },
  sell: { quantity: true, price: true, fee: true, ratio: false },
  dividend: { quantity: true, price: true, fee: true, ratio: false },
  split: { quantity: false, price: false, fee: false, ratio: true },
  transfer_in: { quantity: true, price: true, fee: true, ratio: false },
  transfer_out: { quantity: true, price: true, fee: true, ratio: false },
};

/**
 * The fields for one kind. An unknown kind gets the buy/sell set.
 *
 * The fallback is the tolerant direction and it is safe because the backend refuses the
 * kind anyway: a kind this build has not been told about renders a form that posts and
 * comes back `unsupported_kind`, which is a sentence. Drawing nothing would be a form
 * with a submit button and no inputs, which reads as broken.
 */
export function fieldsFor(kind: string): FieldSet {
  return FIELDS[kind] ?? FIELDS.buy;
}

/**
 * Which kind the form is filled for, from the URL.
 *
 * The kind selector is a set of links rather than a `<select>` with an `onChange`,
 * because changing it changes which inputs are drawn and there is no client JavaScript
 * to redraw them. So the kind is a URL parameter like everything else on this page.
 *
 * `offered` comes from the wire. An absent or unrecognised value takes the first offered
 * kind rather than a literal, so this function has no opinion about what `buy` is.
 */
export const KIND_PARAM = "kind";

export function parseKind(params: SearchParams, offered: readonly string[]): string | null {
  if (offered.length === 0) return null;
  const value = one(params[KIND_PARAM]);
  return value !== undefined && offered.includes(value) ? value : offered[0];
}

/** Where a kind tab points: this kind, with the form open and the scope carried. */
export function kindHref(basePath: string, scope: number | null, kind: string): string {
  const parts: string[] = [];
  if (scope !== null) parts.push(`account=${scope}`);
  parts.push(`${ADD_PARAM}=txn`);
  parts.push(`${KIND_PARAM}=${encodeURIComponent(kind)}`);
  return `${basePath}?${parts.join("&")}`;
}

/**
 * The message key for one kind's label.
 *
 * `txn.kind.*` and not a new namespace: the holding detail page's ledger table already
 * labels these seven kinds, and a second set of words for `buy` would let the form and
 * the table it writes into disagree about what a reader is looking at.
 */
export function kindKey(kind: string): string {
  return `txn.kind.${kind}`;
}

/**
 * What the amount field is called, which is not the same question for every kind.
 *
 * For a `dividend` the `price` column holds the **cash per share**, not a trade price --
 * the overload `domain/ledger` documents and the demo fixture records under
 * `a_dividend_price_is_not_a_trade_price`, after the first check against real bars read
 * every dividend row as an impossible trade. Labelling that box "price per unit" is how
 * somebody comes to type one.
 *
 * The two transfers overload it in two **further** ways, and they are the reason this is
 * a lookup rather than one ternary. Neither is a trade either, and the numbers are not
 * interchangeable: on the way in the box wants the **cost basis** carried over from the
 * other broker, which is what every later gain will be measured against, and on the way
 * out it wants what the shares were **worth as they left**, which is what a period return
 * needs to state the withdrawal. Typing today's market price into the incoming box is not
 * a rounding error -- it silently zeroes out every gain the position has ever made, and
 * the figure that comes back looks entirely reasonable.
 *
 * Four labels for one column is a signal about the schema rather than about this file:
 * `price` means "the per-unit amount this row is about" and only `buy` and `sell` mean it
 * literally. Nothing here can fix that; naming each one is the whole of the defence.
 */
const PRICE_LABELS: Record<string, string> = {
  dividend: "txn.add.field.per_share",
  transfer_in: "txn.add.field.cost_basis",
  transfer_out: "txn.add.field.value_out",
};

export function priceLabelKey(kind: string): string {
  return PRICE_LABELS[kind] ?? "txn.add.field.price";
}

/**
 * The one sentence a kind needs under the fields, or `null` for the kinds that need none.
 *
 * Two ternaries in `TxnForm.tsx` until the transfers needed one each. Four branches was
 * the point at which the chain would have started hiding one.
 *
 * The sentences are not decoration. Each one names a decision this form deliberately does
 * not make for the reader: a split needs one row per account because the fold is
 * per-account; a dividend's amount is cash per share and not a trade price; and each
 * transfer's price is a different figure from the other's, which is the mistake with no
 * visible symptom -- the wrong number there is arithmetically fine and silently rewrites
 * every gain the position has.
 */
const KIND_NOTES: Record<string, string> = {
  split: "txn.add.note.split_one_account",
  dividend: "txn.add.note.dividend_per_share",
  transfer_in: "txn.add.note.transfer_in_basis",
  transfer_out: "txn.add.note.transfer_out_value",
};

export function kindNoteKey(kind: string): string | null {
  return KIND_NOTES[kind] ?? null;
}

/**
 * The message key for what happened, or the unreachable sentence.
 *
 * Unrecognised tokens fall back to one message rather than rendering the raw token. A
 * backend outcome this build has no copy for then reads as "something happened that this
 * page does not understand", which is true, instead of as a word in English in the
 * middle of a Chinese page.
 */
export function outcomeKey(outcome: string): string {
  return (WRITE_OUTCOMES as readonly string[]).includes(outcome)
    ? `txn.outcome.${outcome}`
    : `txn.outcome.${UNREACHABLE}`;
}

/**
 * Whether an outcome means a row was appended.
 *
 * One producer, because three things ask: the sentence, whether to keep the form open,
 * and whether the reader is being told to check their figures. `already_written` answers
 * **false** -- it is the successful end of a replay, and nothing was appended by the
 * press that produced it.
 */
export function wroteRow(outcome: string): boolean {
  return outcome === "written";
}

/**
 * The label a selector row carries.
 *
 * The currency is on the row because the price field's unit is decided by the
 * instrument and not by the form -- `services/ledger` reads it off the instrument and
 * there is no field to submit. A reader typing a price into a box with no currency
 * beside it is a reader guessing.
 */
export function instrumentLabel(instrument: Instrument): string {
  const name = instrument.name === null ? "" : ` -- ${instrument.name}`;
  return `${instrument.display_symbol} (${instrument.exchange}, ${instrument.currency})${name}`;
}
