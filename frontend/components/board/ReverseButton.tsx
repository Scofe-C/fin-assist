import { reverseTransaction } from "../../app/actions";
import type { TxnRow } from "../../lib/holding-view";
import type { Translate } from "../../lib/i18n";
import { Button } from "../primitives/Button";

/**
 * The correction control. A plain `<form>` posting to a server action, one per row.
 *
 * ## This is not the edit button the table's note says does not exist
 *
 * `txn` is append-only and that has not changed: pressing this **appends** a row, it does
 * not modify one. What changed in Unit 42 is that the fold learned what to do with the row
 * it appends -- remove it and its target as a pair -- so the affordance can exist at all.
 * Before that, a control whose successful use blanked the portfolio would have been worse
 * than no control, which is exactly what `POST /v1/txn`'s docstring said about offering it.
 *
 * The table's own note is still there and still true, reworded: there is no editing and no
 * deleting, and both rows stay visible afterwards. That is the mechanism, made visible.
 *
 * ## Why a server action and not a client `fetch`
 *
 * The argument `AckForm` makes, and it is stronger here. It works with **no client
 * JavaScript**, and the next paint is already correct because `revalidatePath` re-renders
 * the server tree -- which matters more for a correction than for an acknowledgement,
 * because every figure on the page above this table moves. A client `fetch` would have to
 * either recompute a portfolio in the browser or leave a reader looking at figures that no
 * longer follow from the ledger under them.
 *
 * ## Three hidden fields, and only one of them is the request
 *
 * `txn_id` is the whole body. `symbol` and `account` exist so the action can rebuild the
 * page the reader was on: the destination is **reconstructed** from the symbol rather than
 * posted as a path, because a redirect target taken from form data is a redirect somebody
 * else can choose. Losing `?account=` on the round trip would silently change what every
 * figure on the page is about.
 *
 * There is no idempotency key, unlike `TxnForm`. A correction's identity is the row it
 * corrects, so the API derives `reverse:{txn_id}` and a second press is an answer rather
 * than a second row.
 *
 * ## `ghost`, and the caller decides whether to render this at all
 *
 * `ghost` is for table row actions -- the one place brief section 5 assigns it, and this is
 * the first row action in the product. Not `danger`: a correction is reversible in the only
 * sense that matters here, since it is itself an append, and colouring it as destructive
 * would say the ledger is losing something.
 *
 * Whether the row is correctable is `holding-view.canReverse`'s question, asked by the
 * caller. Guarding it here as well would put one rule in two places, which is the shape
 * `AckForm`'s own comment records paying for.
 */
export function ReverseButton({
  row,
  symbol,
  accountId,
  t,
}: {
  row: TxnRow;
  symbol: string;
  /** The `?account=` in force, so the redirect lands on the same scope. */
  accountId: number | null;
  t: Translate;
}) {
  return (
    <form action={reverseTransaction}>
      <input type="hidden" name="txn_id" value={String(row.txn_id)} />
      <input type="hidden" name="symbol" value={symbol} />
      {accountId === null ? null : (
        <input type="hidden" name="account" value={String(accountId)} />
      )}
      <Button variant="ghost" type="submit" title={t("txn.reverse.title")}>
        {t("txn.reverse.action")}
      </Button>
    </form>
  );
}
