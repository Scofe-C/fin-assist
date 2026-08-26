import { addAccount } from "../../app/actions";
import {
  createOutcomeKey,
  createdAccount,
  kindKey,
  type AccountPanel,
} from "../../lib/account-form";
import type { Translate } from "../../lib/i18n";
import { Button } from "../primitives/Button";

/**
 * Create an account the seed never had.
 *
 * `account` had one writer from migration 020 until Unit 43: that migration, which seeds
 * Main brokerage, Retirement and Crypto exchange. They are demo data, and until this form
 * the only way to be rid of them was to write another migration -- so the scope switcher
 * spoke somebody else's vocabulary permanently.
 *
 * Everything about its shape follows the two rules the other two forms on this panel
 * follow: no client JavaScript, and every decision in a pure module `vitest` can reach.
 *
 * ## Three controls, and only one of them is free text
 *
 * `kind` and `base_currency` are closed sets that arrive **on the wire** from
 * `GET /v1/accounts/all`, for the reason `lib/account-form.ts` states: a hard-coded list
 * in JSX goes stale the day the closed set moves, and the staleness is invisible because
 * the form keeps rendering the wrong one. So they are `<select>` elements over what the
 * server offered, and if it offered nothing the panel refuses to draw rather than showing
 * a control whose activation cannot succeed.
 *
 * ## A one-option control is still a control here, unlike the instrument form
 *
 * `InstrumentForm` renders a single-currency venue as text plus a hidden field, because
 * there the currency is *determined* by the venue -- offering it would be offering
 * something whose every activation does nothing. An account's currency is a real choice
 * that happens to have two answers today and will have more when a venue is added, and
 * `default_currency` preselects the user's own. Collapsing it while the set is small
 * would make adding a venue a frontend change as well as a backend one.
 *
 * ## There is no idempotency key and no `is_active`
 *
 * An account's identity **is** `(user_id, name)`, so the table is the deduplication and a
 * second press answers `already_exists` -- the same asymmetry with `TxnForm` that
 * `InstrumentForm` has. And a create that could arrive already closed is a state with no
 * reader; closing is the other control on this panel, because it is its own decision with
 * its own refusals.
 */
export function AccountForm({
  panel,
  scope,
  t,
}: {
  panel: AccountPanel;
  /** The `?account=` in force, so the redirect lands on the same scope. */
  scope: number | null;
  t: Translate;
}) {
  return (
    <form action={addAccount} className="flex flex-col gap-3">
      {scope === null ? null : <input type="hidden" name="account" value={String(scope)} />}

      <label className="flex flex-col gap-1 text-sm">
        <span className="label">{t("account.add.field.name")}</span>
        <input
          type="text"
          name="name"
          required
          maxLength={200}
          placeholder={t("account.add.placeholder.name")}
          className="h-9 rounded-control border border-control-edge bg-page px-2 text-sm"
        />
      </label>

      <label className="flex flex-col gap-1 text-sm">
        <span className="label">{t("account.add.field.kind")}</span>
        {/* A `<select>` and not a segmented control: four options in a 132px-capable
            column is a row that wraps, and the brief gives segmented controls to two- and
            three-way choices. */}
        <select
          name="kind"
          defaultValue={panel.kinds[0]}
          className="h-9 rounded-control border border-control-edge bg-page px-2 text-sm"
        >
          {panel.kinds.map((kind) => (
            <option key={kind} value={kind}>
              {t(kindKey(kind))}
            </option>
          ))}
        </select>
      </label>

      <label className="flex flex-col gap-1 text-sm">
        <span className="label">{t("account.add.field.currency")}</span>
        <select
          name="base_currency"
          // The user's own reporting currency, because nothing reads
          // `account.base_currency` yet -- so asking somebody to choose from scratch would
          // be asking a question this build cannot act on.
          defaultValue={panel.default_currency}
          className="h-9 rounded-control border border-control-edge bg-page px-2 text-sm"
        >
          {panel.currencies.map((currency) => (
            <option key={currency} value={currency}>
              {currency}
            </option>
          ))}
        </select>
      </label>

      {/* Said rather than implied. `account.base_currency` is what the account is
          denominated in and NOT what the portfolio is reported in -- migration 020 puts a
          `COMMENT ON` on the column saying conflating them is how a multi-currency report
          becomes wrong in a way that looks right. A form that asked for "currency" with no
          note is how somebody comes to answer the other question. */}
      <p className="text-xs text-fg-muted">{t("account.add.note.currency")}</p>

      <div>
        <Button variant="primary" type="submit">
          {t("account.add.submit")}
        </Button>
      </div>
    </form>
  );
}

/**
 * What the last create did, as one sentence.
 *
 * Its own component beside the form rather than inside it, matching `TxnOutcome` and
 * `InstrumentOutcome`: the outcome arrives in the URL and outlives the form being closed,
 * so a reader who created an account and shut the panel still sees what happened.
 *
 * Weight rather than hue. A refusal is not a loss and a create is not a gain, and the
 * red/green pair means only those two things.
 */
export function AccountOutcome({ outcome, t }: { outcome: string; t: Translate }) {
  return (
    <p className={`text-sm ${createdAccount(outcome) ? "text-fg" : "text-fg-muted"}`}>
      {t(createOutcomeKey(outcome))}
    </p>
  );
}
