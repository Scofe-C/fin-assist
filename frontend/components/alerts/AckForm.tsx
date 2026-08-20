import { acknowledgeAlert } from "../../app/actions";
import type { AlertRow } from "../../lib/alerts-view";
import type { Translate } from "../../lib/i18n";
import { Button } from "../primitives/Button";

/**
 * The acknowledge control. A plain `<form>` posting to a server action.
 *
 * ## Why a server action and not a second BFF route
 *
 * `app/api/chat/` is the only route handler in the frontend, and its own docstring says it
 * exists "because a read needs none". A write does not need one either: the chat route is a
 * **pipe** -- SSE has to stream to the browser, so something has to sit in the middle. An
 * acknowledgement has no browser-side response worth streaming, so it is a form submission,
 * which is the pattern `app/actions.ts` already established for both preference cookies.
 *
 * What that buys is the property those toggles have: it works with **no client JavaScript**,
 * and the next paint is already correct because `revalidatePath` re-renders the server tree.
 * A client `fetch` would have to either optimistically move the chip -- claiming a state
 * transition before the database agreed -- or leave the page stale until something else
 * invalidated it.
 *
 * ## Why the pair travels in hidden fields
 *
 * An alert's identity is (rule, instrument); there is no single id, because `alert_state` has
 * no surrogate key. Both halves are required and neither has a default: an omitted symbol
 * would have to mean "the portfolio-scoped one", which makes an absence carry a value.
 *
 * `account` travels too, and that is not decoration. The action redirects back to this page,
 * and losing `?account=` on the round trip would silently change what every figure on it is
 * about -- the rule `board.scopeHref` exists for.
 *
 * ## `secondary`, per criterion 8
 *
 * Acking is routine. There is no `primary` button anywhere on this page, and `danger` has no
 * consumer at all until deleting a rule is designed -- `alert_rule` versions are kept
 * forever because `alert_event.rule_version` points at them, so "delete" is really
 * `is_current = false` and that is a decision, not a button.
 */
export function AckForm({
  row,
  accountId,
  t,
}: {
  row: AlertRow;
  accountId: number | null;
  t: Translate;
}) {
  // The caller decides whether to render this at all, via `canAcknowledge`. Guarding here
  // as well would put the same rule in two places, and the two would eventually disagree.
  //
  // The `row.symbol === null` early return was that second guard, and it was correct
  // until Unit 27: a portfolio-scoped rule could not fire, so a form for one could
  // never be needed. It can fire now, and refusing to render its form would leave a
  // FIRING alert nobody can answer.
  return (
    <form action={acknowledgeAlert}>
      <input type="hidden" name="rule" value={row.rule_key} />
      {/*
        One of the two, never both and never a placeholder. A portfolio alert is
        addressed by its rule alone, so it submits `scope` and no symbol -- which is
        what lets the action tell "no instrument" from "the symbol did not make it
        into the post".
      */}
      {row.symbol === null ? (
        <input type="hidden" name="scope" value="portfolio" />
      ) : (
        <input type="hidden" name="symbol" value={row.symbol} />
      )}
      {accountId === null ? null : (
        <input type="hidden" name="account" value={String(accountId)} />
      )}
      <Button type="submit" variant="secondary">
        {t("alerts.ack.action")}
      </Button>
    </form>
  );
}
