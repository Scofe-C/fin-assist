import Link from "next/link";

import { type Account, scopeHref } from "../../lib/board";
import type { Translate } from "../../lib/i18n";

/**
 * Which account the page is about. FRONTEND_BRIEF.md section 7's scope switcher.
 *
 * ## Links, not a select
 *
 * The scope is a URL parameter, so every scope is a shareable address and the back
 * button means what it looks like it means. A `<select>` would need client JavaScript to
 * navigate and would put the current scope somewhere a screen reader announces as a form
 * control rather than as where you are.
 *
 * It also means this component ships no JavaScript at all, which matters because the
 * page it sits on is a Server Component that renders differently per scope: a client
 * switcher would have to refetch and re-render what the server can just send.
 *
 * ## `All accounts` is first and is the default
 *
 * The brief calls it the primary state rather than an edge case. It is also the scope
 * whose numbers are the least like a broker statement -- it folds each account
 * separately and sums, so the average cost on a row is a blend across accounts while
 * each account's own view shows the average that account actually has. Nothing on
 * screen can convey that, and it is why the per-account scopes exist.
 *
 * ## Flat, not nested routes
 *
 * `?account=` rather than `/accounts/[id]/holdings`. Nesting multiplies every page by
 * every account and leaves nowhere to stand for the combined view -- which is the
 * default. The parameter also lets the Ask panel read the scope a question was asked
 * under without owning a route.
 */
export function ScopeSwitcher({
  accounts,
  current,
  t,
  basePath = "/",
  stacked = false,
}: {
  accounts: readonly Account[];
  /** The `?account=` value as it arrived, or null for the combined view. */
  current: number | null;
  t: Translate;
  /**
   * Which route the links point at, so changing scope stays on the page you are on.
   *
   * It was hard-coded to `/`, which was invisible while the switcher only existed on the
   * board and became a defect the moment the nav rail put it on every page: from `/chat`,
   * picking an account navigated to the holdings table. The scope is a lens on the current
   * view, not a way to leave it.
   */
  basePath?: string;
  /**
   * One per line, for the nav rail. A row of chips is right in a page header and wrong
   * in a 132px column, where it would wrap after every item anyway -- and wrapping is
   * not the same as stacking: it leaves the last row ragged and the hit targets uneven.
   */
  stacked?: boolean;
}) {
  // One account is not a choice. Rendering a switcher over it would imply a dimension
  // the data does not have, which is the reason this control did not exist until there
  // was an `account` table to read.
  //
  // Unit 43 made closing an account possible and this component needed **no** change for
  // it, which is worth recording because the unit's plan predicted one. A bookmark
  // carrying a closed account's id does not reach here as an unknown `current`:
  // `board.scopeFromParam` already resolves an id it cannot match to `null`, so the page
  // renders the combined view and this switcher highlights "All accounts" -- consistent
  // with the figures beside it. That tolerance is deliberate and its docstring says why.
  // The place a closed account's id *is* still visible is `TxnTable`'s account column,
  // where the row's own account is not the URL's.
  if (accounts.length < 2) return null;

  return (
    <nav
      aria-label={t("scope.label")}
      className={
        stacked
          ? "flex flex-col items-stretch gap-0.5"
          : "flex flex-wrap items-center gap-1"
      }
    >
      <Scope
        href={scopeHref(basePath, null)}
        active={current === null}
        label={t("scope.all")}
        abbreviate={stacked}
      />
      {accounts.map((account) => (
        <Scope
          key={account.account_id}
          href={scopeHref(basePath, account.account_id)}
          active={current === account.account_id}
          label={account.name}
          abbreviate={stacked}
        />
      ))}
    </nav>
  );
}

function Scope({
  href,
  active,
  label,
  abbreviate,
}: {
  href: string;
  active: boolean;
  label: string;
  /**
   * In the rail, where section 7 gives the 1024-1280 band 38 pixels. The full label and
   * its initial are both rendered and one is hidden by CSS, so this ships no JavaScript
   * and the served HTML is the same at every width.
   *
   * The initial is not the whole story and is not meant to be: `title` and `aria-label`
   * carry the full name, so the control is never identified by one letter alone. Two
   * accounts can share a first letter, which is exactly why the accessible name is the
   * name and not the abbreviation.
   */
  abbreviate?: boolean;
}) {
  return (
    <Link
      href={href}
      title={abbreviate ? label : undefined}
      aria-label={abbreviate ? label : undefined}
      // `aria-current="page"` rather than colour alone, and the active scope is the
      // filled one -- the same ink inversion the segmented control uses, so a reader who
      // has learned one control has learned this one.
      aria-current={active ? "page" : undefined}
      className={
        "rounded-control border px-2 py-0.5 text-xs " +
        "focus-visible:outline-2 focus-visible:outline-offset-2 " +
        "focus-visible:outline-fg-interactive " +
        (abbreviate ? "text-center xl:text-left " : "") +
        (active
          ? "border-fg bg-fg text-page"
          : "border-control-edge text-fg-muted hover:border-fg-muted hover:text-fg")
      }
    >
      {abbreviate ? (
        <>
          <span className="hidden xl:inline">{label}</span>
          <span aria-hidden="true" className="xl:hidden">
            {label.slice(0, 1)}
          </span>
        </>
      ) : (
        label
      )}
    </Link>
  );
}
