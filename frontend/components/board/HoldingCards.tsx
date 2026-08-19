import { MISSING, ageParts, fmtMoney, fmtQty, fmtSignedMoney } from "../../lib/money";
import {
  type PnlCell,
  type Portfolio,
  type PositionRow,
  asOfKind,
  dateOnlyUtc,
  pnlCell,
  pnlToneClass,
  priceAsOfLabel,
  rowIsGreyed,
  rowState,
  simulatedSymbols,
  timeOfDayUtc,
} from "../../lib/board";
import Link from "next/link";

import { holdingHref, rowAccessibleName } from "../../lib/holding-view";
import { type Translate } from "../../lib/i18n";
import { Chip } from "../primitives/Chip";
import { StatusToken } from "../primitives/StatusToken";

/**
 * The holdings list below 768px. FRONTEND_BRIEF.md section 7 and page-holdings.md's
 * responsive block: the table becomes cards, and the cards have **one shape in every
 * state**.
 *
 * ## Why the shape is fixed rather than conditional
 *
 * Both documents say the same thing in the same words -- "row height never changes", "row
 * height is identical across all states so the list never jumps while scrolling". So this
 * renders four slots and always renders all four:
 *
 * ```
 * SYMBOL exchange                        market value, or the token that replaced it
 * 396 @ 194.85 USD                       190.05 USD  19:39:05Z
 * ```
 *
 * An unpriced holding puts a status token where the money figure goes and a qualifier
 * where the price goes -- it does not drop a line, and it does not grow one. A list whose
 * rows change height as you scroll past a stale price is a list you cannot scan, and the
 * states that change height are exactly the ones worth noticing.
 *
 * ## It shares every decision with the table, and computes none of its own
 *
 * `rowState`, `pnlCell`, `asOfKind` and `rowIsGreyed` are the same four pure functions
 * `HoldingsTable` reads, from `lib/board.ts`. That is not tidiness: the collapse the brief
 * forbids by name -- `missing` rendered as `unavailable` -- shipped once as three lines of
 * JSX that no test could reach, and a second copy of those branches here would be a second
 * chance to make it. This file chooses layout and nothing else.
 *
 * Not a `<table>` with CSS-changed display, and not a duplicate of the table's markup. A
 * table whose rows are re-laid-out as blocks keeps its header, its column semantics and
 * its `aria` roles while looking like something else, which is worse for a screen reader
 * than either honest structure.
 */
export function HoldingCards({
  portfolio,
  rows,
  scope,
  t,
}: {
  portfolio: Portfolio;
  /** Already filtered and ordered, so the cards and the table agree on both. */
  rows: readonly PositionRow[];
  /** Carried into each card's detail link, so the scope survives the hop. */
  scope: number | null;
  t: Translate;
}) {
  const simulated = simulatedSymbols(portfolio);
  return (
    <ul className="divide-rule divide-y">
      {rows.map((row) => (
        <Card
          // instrument is UNIQUE (exchange, display_symbol), so the symbol alone is not
          // an identity and a dual-listed one would collide.
          key={row.exchange + ":" + row.symbol}
          row={row}
          base={portfolio.base_currency}
          scope={scope}
          simulated={simulated.has(row.symbol)}
          t={t}
        />
      ))}
    </ul>
  );
}

function Card({
  row,
  base,
  scope,
  simulated,
  t,
}: {
  row: PositionRow;
  base: string;
  scope: number | null;
  simulated: boolean;
  t: Translate;
}) {
  const cell = pnlCell(row);
  const state = rowState(row);
  const reason = row.unavailable_reason ?? undefined;

  return (
    <li
      // The greying is on the whole card for the same reason it is on the whole `<tr>`:
      // market value and P&L are that one price times something, and are exactly as old.
      // `relative` is what `.row-link` stretches against, the same pairing the table uses --
      // so a card is one tap target and one tab stop, not a symbol you have to hit exactly.
      className={"relative py-2 " + (rowIsGreyed(row) ? "row-stale" : "")}
      title={reason}
    >
      <div className="flex items-baseline justify-between gap-3">
        <span className="mono text-sm font-medium">
          {/* The same single anchor and the same accessible name the table's row carries,
              from the same pure function -- a second name assembled here would be a second
              chance to leave the data state out of it, which is the half a screen reader has
              no other way to get. */}
          <Link
            className="row-link hover:text-fg"
            href={holdingHref(row.symbol, scope)}
            aria-label={rowAccessibleName(row, t)}
          >
            {row.symbol}
          </Link>
          <span className="label ml-2">{row.exchange}</span>
        </span>
        <span className="num text-sm">
          {cell === "figure" ? (
            fmtMoney(row.market_value, base)
          ) : (
            <Slot row={row} cell={cell} t={t} />
          )}
        </span>
      </div>

      <div className="mt-0.5 flex items-baseline justify-between gap-3">
        <span className="label">
          {fmtQty(row.quantity)} @ {fmtMoney(row.avg_cost, row.currency)}
          {simulated ? (
            <span className="ml-2">
              <Chip>{t("board.simulated")}</Chip>
            </span>
          ) : null}
        </span>
        <span className="label flex items-baseline gap-2">
          {state === "missing" ? (
            <StatusToken kind="no_price" t={t} title={reason} />
          ) : (
            <>
              <span className="num">{fmtMoney(row.price, row.currency)}</span>
              <PriceAge row={row} t={t} reason={reason} />
            </>
          )}
        </span>
      </div>

      {/* The signed figure keeps its own line rather than sharing one, because at this
          width a gain and the price it was computed from would sit close enough to read as
          one number. Always rendered, so the card's height does not depend on its state. */}
      <div className="mt-0.5 flex items-baseline justify-between gap-3">
        <span className="label">{t("board.col.unrealized")}</span>
        {/* `pnlToneClass` rather than a condition written here. The first draft of this
            file wrote its own and put every figure in --fg-stale, so a fresh gain and a
            stale loss were indistinguishable and the money channel carried nothing. */}
        <span className={"num text-xs " + pnlToneClass(row)}>
          {cell === "figure" ? (
            fmtSignedMoney(row.unrealized, base)
          ) : (
            <Slot row={row} cell={cell} t={t} />
          )}
        </span>
      </div>
    </li>
  );
}

/**
 * Whatever replaced the figure. One place, so the two slots that can lose their number
 * cannot disagree about why -- `pnlCell` has already decided, and this only renders it.
 */
function Slot({
  row,
  cell,
  t,
}: {
  row: PositionRow;
  /**
   * `figure` is excluded at the type level rather than handled and ignored. Both callers
   * reach this only when the figure could not be produced, and letting `figure` through
   * would mean one more branch here that must agree with `pnlCell` forever.
   */
  cell: Exclude<PnlCell, "figure">;
  t: Translate;
}) {
  if (cell === "none") return <>{MISSING}</>;
  return <StatusToken kind={cell} t={t} title={row.unavailable_reason ?? undefined} />;
}

/** The same four answers `AsOf` gives in the table, from the same `asOfKind`. */
function PriceAge({ row, t, reason }: { row: PositionRow; t: Translate; reason?: string }) {
  const kind = asOfKind(row);
  if (kind === "none") return <>{MISSING}</>;
  if (kind === "date") return <>{dateOnlyUtc(row.price_as_of as string)}</>;
  if (kind === "time") return <>{priceAsOfLabel(row) ?? MISSING}</>;
  const age = ageParts(row.price_age_seconds);
  if (age === null) return <>{timeOfDayUtc(row.price_as_of as string)}</>;
  return (
    <StatusToken kind="age" age={t("token.age." + age.unit, { n: age.n })} t={t} title={reason} />
  );
}
