import Link from "next/link";

import { addTransaction } from "../../app/actions";
import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import {
  addHref,
  addOpenKey,
  fieldsFor,
  instrumentLabel,
  kindHref,
  kindKey,
  nothingToEnter,
  outcomeKey,
  kindNoteKey,
  priceLabelKey,
  wroteRow,
} from "../../lib/txn-form";
import type { Catalogue } from "../../lib/txn-form";
import { Button, buttonClass } from "../primitives/Button";

/**
 * Append one transaction. The first control in this product that changes what the user
 * owns.
 *
 * ## No client JavaScript, which is what shapes everything else here
 *
 * `/holdings` ships zero client JavaScript and that is a stated property of the page.
 * So the kind selector is a row of **links** rather than a `<select>` with an
 * `onChange`: choosing a kind changes which inputs are drawn, and with no script there
 * is nothing to redraw them. The kind therefore lives in the URL, like the sort and the
 * filter already do, and picking one is a navigation.
 *
 * The cost is a round trip per kind change, which on a server-rendered page is one
 * request for markup that was going to be rendered anyway. The gain is that the form
 * works with scripting off and that `fieldsFor` -- the decision about which inputs a
 * kind needs -- is a pure function with a test, rather than a chain of `&&` in here that
 * `vitest.config.ts` could never reach.
 *
 * ## `external_id` is generated here, on the server, when the form is drawn
 *
 * It is the whole idempotency story. `txn` is append-only with no delete, so a
 * double-click or a resubmitted POST must not append twice -- and the id belongs to the
 * *rendered form* rather than to the press, so re-posting the same markup is a no-op the
 * API reports as `already_written`. Generating it in the action instead would make every
 * submission a fresh write and the property would silently not exist.
 *
 * `crypto.randomUUID` rather than a counter or a timestamp: two readers of one page must
 * not collide, and a timestamp at second resolution is exactly the collision a fast
 * double-submit would produce -- which would look like idempotency working.
 *
 * ## There is no currency field, and no sign control
 *
 * The currency is read off the instrument by `services/ledger`, because
 * `domain/valuation` assumes every input's currency is the instrument's. It is shown on
 * the selector row so a reader typing a price knows the unit, but there is nothing to
 * submit and therefore nothing that can disagree.
 *
 * The quantity is unsigned. `domain/ledger.signed_quantity` makes a sell negative,
 * because negating a decimal string is arithmetic and this file may not do arithmetic.
 */
export function TxnForm({
  catalogue,
  accounts,
  kind,
  scope,
  t,
}: {
  catalogue: Catalogue;
  accounts: readonly Account[];
  kind: string;
  scope: number | null;
  t: Translate;
}) {
  const fields = fieldsFor(kind);
  const noteKey = kindNoteKey(kind);
  const nothing = nothingToEnter({
    instruments: catalogue.instruments.length,
    accounts: accounts.length,
  });

  if (nothing !== null) {
    // Not an empty form. A selector with nothing in it is a control whose activation
    // cannot succeed, which this repo has now refused twice -- once for a row that
    // linked nowhere and once for the `1H` range.
    //
    // Which sentence, and which way out, is `txn-form.nothingToEnter`'s: this was one
    // sentence for two causes and it named neither remedy, so the panel's own buttons --
    // the only controls that fix it -- were off screen at the moment they were wanted.
    //
    // `buttonClass` and not the underline used for the hint below, because these are the
    // only way forward from a dead end rather than an aside beside a working control.
    // `Button.tsx` records what a bare text link cost in exactly that position.
    return (
      <div className="flex flex-col gap-2">
        <p className="text-sm text-fg-muted">{t(nothing.messageKey)}</p>
        <div className="flex flex-wrap gap-2">
          {nothing.forms.map((form) => (
            <Link key={form} className={buttonClass()} href={addHref("/holdings", scope, form)}>
              {t(addOpenKey(form))}
            </Link>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {/*
        The kind tabs. `aria-current` rather than a disabled control: the active one is
        still a link, so a reader who lands on it by keyboard is not trapped on a dead
        element.
      */}
      <nav className="flex flex-wrap gap-1.5" aria-label={t("txn.add.kind.label")}>
        {catalogue.kinds.map((offered) => (
          <Link
            key={offered}
            href={kindHref("/holdings", scope, offered)}
            aria-current={offered === kind ? "page" : undefined}
            className={
              "inline-flex h-8 items-center rounded-control border px-3 text-sm " +
              "focus-visible:outline-2 focus-visible:outline-offset-2 " +
              "focus-visible:outline-fg-interactive " +
              (offered === kind
                ? "border-fg bg-fg text-page"
                : "border-control-edge text-fg-muted hover:border-fg-muted hover:text-fg")
            }
          >
            {t(kindKey(offered))}
          </Link>
        ))}
      </nav>

      <form action={addTransaction} className="flex flex-col gap-3">
        <input type="hidden" name="kind" value={kind} />
        {/* The scope, so the redirect lands on the same filtered view. Dropping it
            would silently change what every figure on the page is about. */}
        {scope === null ? null : <input type="hidden" name="account" value={String(scope)} />}
        {/* See the docstring: rendered, not generated on submit. */}
        <input type="hidden" name="external_id" value={crypto.randomUUID()} />

        <div className="flex flex-wrap gap-3">
          <Field label={t("txn.add.field.instrument")} name="instrument_id" wide>
            <select
              id="instrument_id"
              name="instrument_id"
              required
              className={FIELD_CLASS + " min-w-64"}
            >
              {catalogue.instruments.map((instrument) => (
                <option key={instrument.id} value={String(instrument.id)}>
                  {instrumentLabel(instrument)}
                </option>
              ))}
            </select>
            {/* Buying something not in the list is two steps, and this is the only place
                that says so. The panel's "add an instrument" button is replaced by the
                close link the moment this form opens, so the control is off screen at
                precisely the moment a reader scrolls the selector and does not find their
                symbol. The one existing sentence about the pair pointed the other way --
                `instrument.add.outcome.created` tells you afterwards that you can now
                pick it.

                An underline rather than `buttonClass`, unlike the dead-end branch above:
                this sits beside a control that works, and a second button here would
                compete with the submit. Same idiom as the empty-filter sentence on this
                page. */}
            <p className="text-sm text-fg-muted">
              {t("txn.add.not_listed")}{" "}
              <Link
                className="underline hover:text-fg"
                href={addHref("/holdings", scope, "instrument")}
              >
                {t(addOpenKey("instrument"))}
              </Link>
            </p>
          </Field>

          <Field label={t("txn.add.field.account")} name="account_id">
            <select id="account_id" name="account_id" required className={FIELD_CLASS}>
              {accounts.map((account) => (
                <option key={account.account_id} value={String(account.account_id)}>
                  {account.name}
                </option>
              ))}
            </select>
          </Field>

          <Field label={t("txn.add.field.trade_date")} name="trade_date">
            <input
              id="trade_date"
              type="date"
              name="trade_date"
              required
              // From the wire, and it has to be: the bound is today in
              // `app_user.timezone`, which the browser cannot compute -- it knows the
              // device's zone and this is a stored setting that may differ. A
              // client-computed max would disagree with the server's refusal.
              max={catalogue.today}
              defaultValue={catalogue.today}
              className={FIELD_CLASS}
            />
          </Field>

          {fields.quantity ? (
            <Field label={t("txn.add.field.quantity")} name="quantity">
              <input
                id="quantity"
                type="text"
                inputMode="decimal"
                name="quantity"
                required
                // No `type="number"`: a number input hands back a value the browser has
                // already parsed and re-serialised, which is a float touching a
                // quantity. `inputMode` gets the numeric keypad on a phone without any
                // of that.
                pattern="[0-9]*[.]?[0-9]*"
                placeholder={t("txn.add.placeholder.quantity")}
                className={FIELD_CLASS}
              />
            </Field>
          ) : null}

          {fields.price ? (
            <Field label={t(priceLabelKey(kind))} name="price">
              <input
                id="price"
                type="text"
                inputMode="decimal"
                name="price"
                required
                pattern="[0-9]*[.]?[0-9]*"
                placeholder={t("txn.add.placeholder.price")}
                className={FIELD_CLASS}
              />
            </Field>
          ) : null}

          {fields.ratio ? (
            <Field label={t("txn.add.field.split_ratio")} name="split_ratio">
              <input
                id="split_ratio"
                type="text"
                inputMode="decimal"
                name="split_ratio"
                required
                pattern="[0-9]*[.]?[0-9]*"
                placeholder={t("txn.add.placeholder.split_ratio")}
                className={FIELD_CLASS}
              />
            </Field>
          ) : null}

          {fields.fee ? (
            <Field label={t("txn.add.field.fee")} name="fee">
              <input
                id="fee"
                type="text"
                inputMode="decimal"
                name="fee"
                pattern="[0-9]*[.]?[0-9]*"
                // Empty is zero, and the action sends "0" rather than "". A required
                // fee field would make somebody type a zero to record a free transfer.
                placeholder="0"
                className={FIELD_CLASS}
              />
            </Field>
          ) : null}
        </div>

        {/* The one sentence this kind has to carry, and it is about a decision this code
            deliberately does not make on the reader's behalf. Which sentence is
            `txn-form.kindNoteKey`'s to decide: it was a chain of ternaries here until four
            kinds wanted one, which is a branch per kind with no test behind any of them. */}
        {noteKey === null ? null : (
          <p className="text-sm text-fg-muted">{t(noteKey)}</p>
        )}

        <div>
          <Button type="submit" variant="secondary">
            {t("txn.add.submit")}
          </Button>
        </div>
      </form>
    </div>
  );
}

const FIELD_CLASS =
  "h-8 rounded-control border border-control-edge bg-page px-2 text-sm " +
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive";

/**
 * A label above its control.
 *
 * A real `<label for>` rather than an `aria-label`, because these are typed into rather
 * than pressed: a visible label is what a reader checks their own entry against, and it
 * is also the larger hit target for the control beneath it.
 */
function Field({
  label,
  name,
  wide,
  children,
}: {
  label: string;
  name: string;
  wide?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={"flex flex-col gap-1 " + (wide === true ? "" : "w-40")}>
      <label className="label" htmlFor={name}>
        {label}
      </label>
      {children}
    </div>
  );
}


/**
 * What happened to the last submission, rendered where the form was.
 *
 * Its own component and not part of `TxnForm`, because a **successful** write closes the
 * form -- the reader wanted the table back -- and the sentence still has to appear. A
 * banner living inside the form would be a banner that only ever showed refusals, which
 * is the shape `proposals-view.orphanOutcome` was written for: every answer removes its
 * own card, so the sentence saying what happened needs somewhere else to render.
 *
 * The separation is **structural, never hue**. On this page the red/green pair means
 * gain and loss, so a write that landed and one that was refused differ by ink weight
 * and by the words -- the same escape freshness and alert state already take.
 */
export function TxnOutcome({ outcome, t }: { outcome: string; t: Translate }) {
  return (
    <p
      className={
        "border-l-2 py-1 pl-3 text-sm " +
        (wroteRow(outcome) ? "border-fg-muted text-fg" : "border-fg-stale text-fg-muted")
      }
    >
      {t(outcomeKey(outcome))}
    </p>
  );
}
