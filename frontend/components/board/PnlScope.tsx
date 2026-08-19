import Link from "next/link";

import type { Translate } from "../../lib/i18n";
import { chipClass } from "../primitives/Chip";

/**
 * Which subject the P&L block describes: the whole portfolio, or one holding.
 *
 * The list comes from the positions already on the page rather than from an endpoint of its
 * own, so it cannot offer a symbol the portfolio does not hold -- the rule `ScopeSwitcher`
 * follows for accounts. Order is the order the rows arrive in, which is the ledger's, so
 * this control and the holdings table agree.
 *
 * **Chips rather than a segmented control, and it is a size decision not a semantic one.**
 * Eleven 32px segments want 770px and the table container is 794px at a docked 1280;
 * `SegmentedControl` does not wrap, so at that width it would either overflow or scroll. A
 * chip is section 5's smaller control and it wraps, which is what a list whose length is the
 * holding count needs. The range control stays a segmented control because its six segments
 * are a fixed, mutually exclusive set of one dimension.
 *
 * `<Link>` and not a button: the subject lives in the URL, so a view of one holding is
 * shareable and the page still ships no client JavaScript.
 */
export function PnlScope({
  symbols,
  active,
  hrefFor,
  t,
}: {
  symbols: readonly string[];
  /** The scope in force, echoed by the backend. `null` is the whole portfolio. */
  active: string | null;
  hrefFor: (symbol: string | null) => string;
  t: Translate;
}) {
  // One holding is not a choice between a portfolio and a part of it -- they are the same
  // series -- so the control would offer two options that draw one line. Same rule
  // `NavRail` applies to a page list of one and `ScopeSwitcher` to itself.
  if (symbols.length < 2) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="label mr-0.5">{t("pnl.subject.label")}</span>
      <Link href={hrefFor(null)} className={chipClass(active === null)}>
        {t("pnl.subject.all")}
      </Link>
      {symbols.map((symbol) => (
        <Link key={symbol} href={hrefFor(symbol)} className={`mono ${chipClass(active === symbol)}`}>
          {symbol}
        </Link>
      ))}
    </div>
  );
}
