import Link from "next/link";

import {
  fxConversion,
  simulatedSymbols,
  type Portfolio,
  type PositionRow,
  type SortColumn,
  asOfKind,
  dateOnlyUtc,
  pnlCell,
  pnlToneClass,
  priceAsOfLabel,
  rowIsGreyed,
  rowState,
  staleLabelKey,
  timeOfDayUtc,
} from "../../lib/board";
import type { HoldingsView } from "../../lib/holdings-view";
import { type Translate } from "../../lib/i18n";
import {
  FIXED_COLUMNS,
  TIER_FULL_PX,
  TIER_TABLE_PX,
  colWidth,
  isShed,
} from "../../lib/table-widths";
import { MISSING, ageParts, fmtMoney, fmtPct, fmtQty, fmtSignedMoney } from "../../lib/money";
import { holdingHref, rowAccessibleName } from "../../lib/holding-view";
import { Chip } from "../primitives/Chip";
import { StatusToken } from "../primitives/StatusToken";
import { WeightBar } from "./WeightBar";

/**
 * FRONTEND_BRIEF.md section 6 and page-holdings.md's matrix, which is where this
 * page earns its keep. Five renderings, and reading down the columns is the point:
 *
 *   fresh        price, a time, a signed figure, a weight
 *   stale        the same, whole row greyed, the time replaced by an age
 *   unavailable  the last known price is kept; the figures are not
 *   missing      "no price"; there was never anything to keep
 *   no_fx_rate   priced and current, and still not statable in the base currency
 *
 * **What is lost, and where it is lost, differs per state.** stale keeps its number;
 * unavailable keeps the price and loses the number; missing loses both. That is the
 * whole reason there are five rows and not three.
 *
 * ## A token sits in the column whose value it replaces
 *
 * No colSpan, and no sentence in a cell. The previous version of this file collapsed
 * the four price-derived columns into one cell reading "data unavailable - last known
 * 61,300.00 USD at 20:34:24Z", on the argument that four em dashes invite a reader to
 * hunt for numbers that do not exist. That argument was against four *bare* dashes,
 * and it does not reach this table: the matrix prints the last known price in Last,
 * its age in As of, and one token in the column that genuinely cannot be computed.
 * More information than the sentence carried, and in a shape a reader can scan
 * downward.
 *
 * ## Hue is money's alone
 *
 * A P&L figure is coloured only when its price is current. A loss computed from a
 * 47-minute-old price is not a quotable loss, so a stale row's figure goes in
 * --fg-stale and not --fg-down -- otherwise the strongest signal on the page would be
 * carried by the row whose numbers are least trustworthy. Every figure also carries a
 * sign, because direction is never colour alone.
 *
 * **That decision is `board.pnlTone`, not this file.** It used to be a `signClass` local
 * to this component with a second condition inline beside it, and when the card layout
 * arrived it needed the same answer, reproduced it from memory and got it wrong -- every
 * figure came out --fg-stale. The paragraph above still describes the behaviour; it no
 * longer describes where the behaviour is decided, and this note is here so the next
 * reader does not add a third copy.
 *
 * ## It is no longer a client component
 *
 * The sort was the only reason it was one, and the sort now lives in the URL: the headers
 * are `<Link>`s and the page re-renders server-side from its own fetch. That is what
 * `page-holdings.md` asks for -- "sort state and filter live in the URL so a view is
 * shareable" -- and it costs nothing, since this table ships no other interaction. The
 * ordering itself is `lib/holdings-view.applyView`, over `lib/board.compareRows`, which
 * parses nothing.
 *
 * `rows` is passed rather than read from `portfolio.positions`, because a filter can remove
 * some: the caller decides which rows a view shows and this renders them. `portfolio` is
 * still needed whole, for the base currency and the simulated list, and those are facts
 * about the portfolio rather than about the visible subset.
 */

type Column = {
  key: SortColumn;
  labelKey: string;
  numeric: boolean;
};

const SORTABLE_LEADING: readonly Column[] = [
  { key: "symbol", labelKey: "board.col.symbol", numeric: false },
  { key: "quantity", labelKey: "board.col.quantity", numeric: true },
  { key: "avg_cost", labelKey: "board.col.avg_cost", numeric: true },
  { key: "price", labelKey: "board.col.price", numeric: true },
];

const SORTABLE_TRAILING: readonly Column[] = [
  { key: "market_value", labelKey: "board.col.market_value", numeric: true },
  { key: "unrealized", labelKey: "board.col.unrealized", numeric: true },
];

export function HoldingsTable({
  portfolio,
  rows,
  view,
  scope,
  hrefFor,
  t,
}: {
  portfolio: Portfolio;
  /** Already filtered and ordered, by `lib/holdings-view.applyView`. */
  rows: readonly PositionRow[];
  view: HoldingsView;
  /**
   * The `?account=` in force. Each row's detail link carries it, because moving between two
   * pages must not silently change what the figures are about -- the rule `scopeHref` already
   * applies to the nav links and `pnlHref` to the range control.
   */
  scope: number | null;
  /** Where a column header points. The page owns it, because it knows its own path. */
  hrefFor: (column: SortColumn) => string;
  t: Translate;
}) {
  // Once per table rather than once per row: the backend already decided which symbols
  // these are, and this is a membership test over its answer.
  const simulated = simulatedSymbols(portfolio);

  return (
    // The scroll container, and it is a floor rather than the answer. The tiers in
    // `globals.css` are what should keep the table inside its container; `min-width` plus
    // `overflow-x-auto` is what makes being wrong about that *visible*. Before this, the
    // unrealized and weight columns were painted outside the section with
    // `overflow-x: visible` -- they existed, sat off screen, and nothing scrolled to
    // them, which is the worse half of a width defect.
    <div className="overflow-x-auto">
      <table
        // `mono` on the table, not only on the cells. Every `<col>` allowance below is in
        // `ch`, and `ch` resolves in the element's *own* font -- so without this the
        // widths were computed in IBM Plex Sans while the cells rendered in Plex Mono.
        // Both faces put the zero glyph at 0.6em, which is why the wrong premise was
        // invisible rather than wrong; it is still the wrong premise.
        className="holdings-table w-full table-fixed text-sm mono"
        // Both tiers' requirements, so the stylesheet can pick one per container
        // width. The numbers come from the module rather than being written twice.
        style={
          {
            "--table-min-full": `${TIER_FULL_PX}px`,
            "--table-min-shed": `${TIER_TABLE_PX}px`,
          } as React.CSSProperties
        }
      >
        {/* Fixed widths, sized against the longer of the two locales per column, because
            FRONTEND_BRIEF.md section 4 requires that switching language reflows nothing.
            Auto layout would: `unavailable` is eleven latin characters and its Chinese form
            is three CJK ones, which in a monospace face is roughly six -- so every column
            holding a token would resize, and a reader comparing two languages would see
            the whole table move.

            **The allowances live in `lib/table-widths.ts` and are measured, not chosen.**
            They were seven literals here, and they were grown by 2ch each to pay for the
            `pl-3` below -- which took their total past the container and made `table-fixed`
            hand the unspecified symbol column zero width, so its content painted on top of
            the quantity column. Nothing computed the sum, so nothing could notice. That
            module is now the sum, and a test adds it up.

            Each allowance includes its cell's padding, because `table-fixed` with
            `box-sizing: border-box` measures a declared width inclusive of it. The padding
            is `pl-3` on the numeric columns rather than a symmetric `px`, because
            right-aligned text ends at its own right edge: the gap that needs defending is
            on a cell's *left*, against the column before it. */}
        <colgroup>
          {/* Symbol: still no width, so it still absorbs whatever the fixed columns
              leave. What changed is that the remainder can no longer be negative -- the
              table's `min-width` above reserves `SYMBOL_MIN_CH` for it, so a container
              too narrow scrolls instead of crushing this column to nothing. */}
          <col />
          {FIXED_COLUMNS.map((column) =>
            column.shed ? (
              // Width through a custom property, because the container query has to be
              // able to take it back to zero: hiding the cells alone would leave the
              // colgroup still holding the space, which is the whole quantity being
              // reclaimed.
              <col
                key={column.key}
                className="shed-col"
                style={{ "--col-w": colWidth(column) } as React.CSSProperties}
              />
            ) : (
              <col key={column.key} style={{ width: colWidth(column) }} />
            ),
          )}
        </colgroup>
        <thead>
          <tr className="border-b border-border">
            {SORTABLE_LEADING.map((column) => (
              <SortableTh
                key={column.key}
                column={column}
                view={view}
                href={hrefFor(column.key)}
                t={t}
              />
            ))}
            {/* Not sortable: this cell holds a time, an age or a date depending on the
                row, so there is no single ordering it could mean. Price is the column a
                reader sorts to find old data, and the tail grouping already collects
                the rows that have no price at all. */}
            <PlainTh labelKey="board.col.as_of" t={t} />
            {SORTABLE_TRAILING.map((column) => (
              <SortableTh
                key={column.key}
                column={column}
                view={view}
                href={hrefFor(column.key)}
                t={t}
              />
            ))}
            {/* The one column on this page that is a share, and `/`'s allocation block is
                a share of something else -- market value here, cost basis there. The two
                differ by a percentage point on the same holding, which is exactly small
                enough to read as an inconsistency rather than as a different question, so
                the header names its denominator on hover. `page-portfolio.md` forbids
                switching denominators silently within one block; two blocks disagreeing at
                the same moment is the same problem wearing different clothes. */}
            <PlainTh
              labelKey="board.col.weight"
              columnKey="weight"
              titleKey="board.col.weight.title"
              t={t}
            />
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            // instrument is UNIQUE (exchange, display_symbol), so a dual-listed symbol
            // is two rows and the symbol alone is not an identity.
            <Row
              key={row.exchange + ":" + row.symbol}
              row={row}
              base={portfolio.base_currency}
              scope={scope}
              simulated={simulated.has(row.symbol)}
              t={t}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * `shed-cell` when this column is one of the two that leave a narrow container.
 *
 * The key is passed rather than the answer so that the header and the body cells ask
 * `lib/table-widths.ts` the same question. A hard-coded list in each would be two
 * definitions of one set, which in this codebase has produced a defect every single time.
 */
function shedClass(columnKey: string): string {
  return isShed(columnKey) ? "shed-cell " : "";
}

function Row({
  row,
  base,
  scope,
  simulated,
  t,
}: {
  row: PositionRow;
  base: string;
  /** The `?account=` in force, carried into the detail link so the scope survives the hop. */
  scope: number | null;
  /** From `data_quality.simulated`, so the allowlist has exactly one producer. */
  simulated: boolean;
  t: Translate;
}) {
  const state = rowState(row);
  const cell = pnlCell(row);
  const valued = cell === "figure";
  const conversion = fxConversion(row);
  // unavailable_reason is backend prose and therefore English in a Chinese UI, so it
  // lives here and never in a cell. It is present on valued stale rows too, which is
  // why nothing branches on it.
  const reason = row.unavailable_reason ?? undefined;

  return (
    // `relative` is the containing block the row-wide hit area needs. See `.row-link` in
    // globals.css: one anchor and one tab stop per row, never one per cell.
    <tr
      className={
        "relative border-b border-border last:border-0 " + (rowIsGreyed(row) ? "row-stale" : "")
      }
      title={reason}
    >
      <td className="mono py-1.5 pr-3">
        {/* The row's single tab stop. Its accessible name is built by
            `holding-view.rowAccessibleName`, which combines the symbol, the quantity and the
            **display state** -- so a screen reader hears `unavailable` without needing the
            column that carries it visually. Deliberately not built inline here: a name
            assembled in JSX is a decision no test can reach, and this project has shipped
            that defect three times. */}
        <Link
          className="row-link hover:text-fg"
          href={holdingHref(row.symbol, scope)}
          aria-label={rowAccessibleName(row, t)}
        >
          {row.symbol}
        </Link>
        <span className="label ml-2">{row.exchange}</span>
        {state === "stale" ? (
          // Why it is greyed, not merely that it is: a settled close and a late tick
          // are both stale and call for different reading.
          <span className="label ml-2">{t(staleLabelKey(row))}</span>
        ) : null}
        {simulated ? (
          // A price that came from no market. A `Chip` rather than a colour, because
          // hue is the direction of money and this is not a money fact -- and rather
          // than a `StatusToken`, because a token replaces a value it cannot compute
          // and this figure exists. It is simply not a real one.
          <span className="ml-2">
            <Chip>{t("board.simulated")}</Chip>
          </span>
        ) : null}
      </td>

      <td className="num py-1.5 pl-3">{fmtQty(row.quantity)}</td>
      {/* The cell stays in the row whatever the tier -- removing it shifts every later
          cell one column left, which put figures under the wrong headings. Only the
          content is hidden. */}
      <td className={shedClass("avg_cost") + "num py-1.5 pl-3"}>
        <span className="shed-inner">{fmtMoney(row.avg_cost, row.currency)}</span>
      </td>

      <td className="num py-1.5 pl-3">
        {state === "missing" ? (
          <StatusToken kind="no_price" t={t} title={reason} />
        ) : (
          fmtMoney(row.price, row.currency)
        )}
      </td>

      <td className="num py-1.5 pl-3">
        <AsOf row={row} t={t} reason={reason} />
      </td>

      <td className="num py-1.5 pl-3">
        {valued ? fmtMoney(row.market_value, base) : MISSING}
        {/* The conversion that produced the figure above, on a second line and only
            when there was one. A row priced in EUR and valued in USD does not
            reconcile on its face without it: quantity times price gives the foreign
            amount, not this one. `fxConversion` decides; this only renders. */}
        {/* Not `whitespace-nowrap`. Measured at 157px inside a 139px cell, it spilled into
            the unrealized column beside it -- and it was also setting the whole column's
            budget: 21 characters of tracked uppercase 11px mono made market value the
            widest column in the table, wider than any figure in it. Wrapping costs nothing
            here, because this is already a second line. */}
        {valued && conversion !== null ? (
          <div className="label mt-0.5 text-fg-stale">
            {t("board.fx.at", { rate: conversion.rate, date: conversion.date })}
          </div>
        ) : null}
      </td>

      <td className="num py-1.5 pl-3">
        {/* Four answers, chosen in lib/board.ts rather than here. When this branch was
            inline it sent a `missing` row down the `unavailable` path -- the one collapse
            the brief forbids by name -- and no test could see three lines of JSX. */}
        {cell === "figure" ? (
          <>
            <span className={pnlToneClass(row)}>
              {fmtSignedMoney(row.unrealized, base)}
            </span>
            <span className="label ml-2">{fmtPct(row.unrealized_pct, 1)}</span>
          </>
        ) : cell === "none" ? (
          // The `no price` token in Last has already said this. A second token here
          // would claim two facts where there is one.
          MISSING
        ) : (
          <StatusToken kind={cell} t={t} title={reason} />
        )}
      </td>

      <td className={shedClass("weight") + "num py-1.5 pl-3"}>
        <span className="shed-inner">
          {valued ? <WeightBar weight={row.weight} /> : MISSING}
        </span>
      </td>
    </tr>
  );
}

function AsOf({ row, t, reason }: { row: PositionRow; t: Translate; reason?: string }) {
  const kind = asOfKind(row);
  if (kind === "none") return <>{MISSING}</>;
  if (kind === "date") {
    return <span className="label">{dateOnlyUtc(row.price_as_of as string)}</span>;
  }
  if (kind === "time") {
    return <span className="label">{priceAsOfLabel(row) ?? MISSING}</span>;
  }
  const age = ageParts(row.price_age_seconds);
  // asOfKind only answers "age" when there is one, so this branch is unreachable
  // through it. Kept because a null here must never render "undefined old".
  if (age === null) {
    return <span className="label">{timeOfDayUtc(row.price_as_of as string)}</span>;
  }
  return (
    <StatusToken kind="age" age={t("token.age." + age.unit, { n: age.n })} t={t} title={reason} />
  );
}

function PlainTh({
  labelKey,
  columnKey,
  titleKey,
  t,
}: {
  labelKey: string;
  /** Absent for a column that always renders. */
  columnKey?: string;
  /** A message key naming what the column means, for a heading that needs disambiguating. */
  titleKey?: string;
  t: Translate;
}) {
  const shed = columnKey === undefined ? "" : shedClass(columnKey);
  return (
    <th
      className={shed + "label py-1 pl-3 text-right font-normal"}
      title={titleKey === undefined ? undefined : t(titleKey)}
    >
      {shed ? <span className="shed-inner">{t(labelKey)}</span> : t(labelKey)}
    </th>
  );
}

function SortableTh({
  column,
  view,
  href,
  t,
}: {
  column: Column;
  view: HoldingsView;
  href: string;
  t: Translate;
}) {
  const active = view.column === column.key;
  return (
    <th
      className={
        shedClass(column.key) +
        "label py-1 font-normal " +
        (column.numeric ? "pl-3 text-right" : "pr-3 text-left")
      }
      aria-sort={active ? (view.direction === "asc" ? "ascending" : "descending") : "none"}
    >
      {/* A link and not a button, because it navigates -- the sorted view is a URL a reader
          can share, and giving a screen reader a button that is really a link is the mistake
          `buttonClass` exists to prevent in the other direction. */}
      <Link
        href={href}
        // `shed-inner` goes on the button rather than on the `<th>`, because the `<th>`
        // has to keep its column: a header cell removed from the row shifts every later
        // header one column left, and then the labels no longer sit over their figures.
        className={
          (isShed(column.key) ? "shed-inner " : "") +
          "hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive"
        }
      >
        {t(column.labelKey)}
        {/* A glyph rather than a colour, so the sorted column is identifiable with hue
            removed entirely. aria-sort on the th is what actually announces it. */}
        <span className="ml-1">{active ? (view.direction === "asc" ? "^" : "v") : ""}</span>
      </Link>
    </th>
  );
}
