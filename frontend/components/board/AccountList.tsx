import { deactivateAccount } from "../../app/actions";
import {
  canClose,
  closeOutcomeKey,
  closedAccount,
  kindKey,
  type AccountRow,
} from "../../lib/account-form";
import type { Translate } from "../../lib/i18n";
import { Button } from "../primitives/Button";
import { StatusToken } from "../primitives/StatusToken";

/**
 * The accounts that exist, and the one thing that can be done to them.
 *
 * This is why the account panel is not purely a form. Creating an account without being
 * able to close one leaves Main brokerage, Retirement and Crypto exchange in the scope
 * switcher for ever, which was the actual complaint -- and the seeded three are exactly
 * the rows nothing in the product could reach.
 *
 * ## Closed accounts are listed, and that is the point
 *
 * `GET /v1/accounts` filters them out because a switcher must not offer a scope nobody
 * can add to. This panel reads `GET /v1/accounts/all` instead, because a panel that could
 * not show a closed account would leave "I closed the wrong one" with no way to even see
 * the mistake. That is the question Unit 42 learned to ask before shipping a write: what
 * repairs a row this gets wrong.
 *
 * There is no re-open control, and its absence is deliberate rather than deferred: an
 * account keeps its name reserved when closed, so re-opening is the same decision as
 * whether a closed name may be reused, and that decision has not been made.
 *
 * ## Two reasons a row has no button, and they are not the same reason
 *
 * An already-closed account has nothing to close. The **last open** one is refused by the
 * backend, because closing it would make every transaction entry answer `unknown_account`
 * -- a successful action that permanently breaks a different feature. `canClose` answers
 * both from the whole list, because the second is not a property of the row; drawing the
 * button anyway would be a press with a sentence at the end of it.
 *
 * ## `ghost`, and no confirmation dialog
 *
 * `ghost` is for table row actions, which is what this is -- the second one in the
 * product after `ReverseButton`. Not `danger`: nothing is deleted, no `txn` is touched,
 * and the row keeps its id. A dialog would need client JavaScript, and the thing it would
 * guard against is undoable in one press by whoever built this list to show closed rows.
 */
export function AccountList({
  accounts,
  scope,
  t,
}: {
  accounts: readonly AccountRow[];
  /** The `?account=` in force, so the redirect lands on the same scope. */
  scope: number | null;
  t: Translate;
}) {
  if (accounts.length === 0) {
    // Not reachable through the product -- migration 020 seeds three and the last one
    // cannot be closed -- and stated anyway, because an empty table with headers reads
    // like a failed fetch.
    return <p className="text-sm text-fg-muted">{t("account.list.empty")}</p>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="mono w-full min-w-[24rem] text-sm">
        <thead>
          <tr className="border-border border-b">
            <Th labelKey="account.col.name" t={t} />
            <Th labelKey="account.col.kind" t={t} />
            <Th labelKey="account.col.currency" t={t} />
            {/* No label. The column holds one control per closable row, and a heading
                would name an action rather than a quantity. The header cell still exists,
                because a `<th>`-less column shifts every row's cells. */}
            <th className="py-1.5 pl-3" />
          </tr>
        </thead>
        <tbody>
          {accounts.map((row) => (
            <tr key={row.account_id} className="border-border/60 border-b last:border-0">
                <td className="py-1.5 pl-3">
                  {row.name}
                  {/* Inline, in the name's own cell, because the state is about this
                      account and not about a figure in another column. Through
                      `StatusToken`, so it is a member of the closed set rather than a
                      `<span>` that merely looks like one -- and therefore never a sentence
                      and never a hue, since closed is not a loss. */}
                  {row.is_active ? null : (
                    <span className="ml-2">
                      <StatusToken kind="closed" t={t} />
                    </span>
                  )}
                </td>
                <td className="py-1.5 pl-3 text-fg-muted">{t(kindKey(row.kind))}</td>
                <td className="py-1.5 pl-3 text-fg-muted">{row.base_currency}</td>
                <td className="py-1.5 pl-3 text-right">
                  {canClose(row, accounts) ? (
                    <form action={deactivateAccount}>
                      <input
                        type="hidden"
                        name="account_id"
                        value={String(row.account_id)}
                      />
                      {scope === null ? null : (
                        <input type="hidden" name="account" value={String(scope)} />
                      )}
                      <Button variant="ghost" type="submit" title={t("account.close.title")}>
                        {t("account.close.action")}
                      </Button>
                    </form>
                  ) : null}
                </td>
            </tr>
          ))}
        </tbody>
      </table>
      {/* Said rather than implied by the absence of a delete control. A reader looking for
          one needs to know there is not one and why, or they conclude the page is
          incomplete -- the same note `TxnTable` carries for the same reason. */}
      <p className="mt-2 text-xs text-fg-muted">{t("account.list.note")}</p>
    </div>
  );
}

/**
 * What the last closure did, as one sentence.
 *
 * A separate component from `AccountOutcome` because the two actions have separate closed
 * sets: `already_exists` is a create's answer and `already_inactive` is a closure's, and
 * one renderer over both would have to pick between two sentences for one token.
 */
export function ClosureOutcome({ outcome, t }: { outcome: string; t: Translate }) {
  return (
    <p className={`text-sm ${closedAccount(outcome) ? "text-fg" : "text-fg-muted"}`}>
      {t(closeOutcomeKey(outcome))}
    </p>
  );
}

function Th({ labelKey, t }: { labelKey: string; t: Translate }) {
  return <th className="label py-1.5 pl-3 text-left font-normal">{t(labelKey)}</th>;
}
