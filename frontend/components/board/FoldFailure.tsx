import type { Translate } from "../../lib/i18n";

/**
 * The fold failure, as a replacement for the whole page.
 *
 * Never a partial holdings list. `domain/ledger` refuses `fee`, `transfer_in`,
 * `transfer_out` and a reversing row rather than skipping them, because skipping one would
 * understate what the user owns -- the one place "missing treated as zero" directly
 * falsifies a holding. The page has to be as loud about that as the fold was.
 *
 * The problem detail is the backend's own sentence and is printed **verbatim, unparsed**.
 * It names the kind, the instrument id and the trade date.
 *
 * `page-holdings.md` also asks this state to name the transaction id and link to the
 * transaction, and neither is possible: `domain/types.Txn` deliberately carries no id --
 * its docstring says the id is "provenance for a human reading the table" while a fold
 * needs only `is_reversal` -- and there is no `/v1/txn` endpoint to link to. The spec line
 * is wrong rather than unimplemented.
 *
 * ## Why it is a component rather than a function inside `app/page.tsx`
 *
 * It was one, and then `/holdings` needed the same state: both pages read the same
 * endpoint, so both meet the same 422. A second copy would have been the fourth instance of
 * the shape this project keeps paying for -- a rendering decision living inside one
 * component, reproduced from memory by the next consumer. `page-holdings.md` and
 * `page-portfolio.md` specify this state identically, so one component is also what the
 * design authority says.
 */
export function FoldFailure({
  detail,
  switcher,
  t,
}: {
  detail: string;
  switcher: React.ReactNode;
  t: Translate;
}) {
  return (
    <div className="mx-auto max-w-2xl py-8">
      {/* The switcher survives this state deliberately: the transaction with no folding
          rule is in exactly one account, and narrowing the scope is how a person finds out
          which. A replacement that removed the only control that could answer the question
          would be a dead end. */}
      <div className="mb-4">{switcher}</div>
      <h1 className="text-lg text-fg">{t("board.fold_failure.title")}</h1>
      <p className="mt-2 text-sm text-fg-muted">{t("board.fold_failure.body")}</p>
      {/* The intro sits before the evidence and the remedy after it, so the order is
          carried by the structure. The copy used to say the transaction was named "below"
          and render it above -- a word describing a layout it did not control. */}
      <p className="mt-4 text-sm text-fg-muted">{t("board.fold_failure.detail")}</p>
      {/* Left rule, no fill: this is the ledger explaining itself, not an alert. */}
      <p className="mono mt-1 border-l-2 border-fg-stale pl-3 text-xs text-fg">{detail}</p>
      <p className="mt-4 text-sm text-fg-muted">{t("board.fold_failure.next")}</p>
    </div>
  );
}
