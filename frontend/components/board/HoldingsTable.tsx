"use client";

import { useState } from "react";

import {
  fxConversion,
  simulatedSymbols,
  type Portfolio,
  type PositionRow,
  type SortColumn,
  type SortDirection,
  asOfKind,
  compareRows,
  dateOnlyUtc,
  pnlCell,
  priceAsOfLabel,
  rowIsGreyed,
  rowState,
  staleLabelKey,
  timeOfDayUtc,
} from "../../lib/board";
import { type Messages, type Translate, makeTranslate } from "../../lib/i18n";
import { MISSING, ageParts, fmtMoney, fmtPct, fmtQty, fmtSignedMoney } from "../../lib/money";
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
 * ## Why this is a client component
 *
 * Only for the sort. A translator is a function and does not cross the server/client
 * boundary, so the page hands over the catalogue and this builds its own -- the
 * pattern ChatClient established. The comparator lives in lib/board.ts and parses
 * nothing.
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
  messages,
}: {
  portfolio: Portfolio;
  messages: Messages;
}) {
  const t = makeTranslate(messages);
  const [sort, setSort] = useState<{ column: SortColumn; direction: SortDirection }>({
    column: "market_value",
    direction: "desc",
  });

  const rows = [...portfolio.positions].sort(compareRows(sort.column, sort.direction));
  // Once per table rather than once per row: the backend already decided which symbols
  // these are, and this is a membership test over its answer.
  const simulated = simulatedSymbols(portfolio);

  const toggle = (column: SortColumn) =>
    setSort((current) =>
      current.column === column
        ? { column, direction: current.direction === "asc" ? "desc" : "asc" }
        : // A new column starts descending for figures and ascending for the symbol,
          // which is what each one is usually being asked.
          { column, direction: column === "symbol" ? "asc" : "desc" },
    );

  return (
    <table className="w-full table-fixed text-sm">
      {/* Fixed widths, sized against the longer of the two locales per column, because
          FRONTEND_BRIEF.md section 4 requires that switching language reflows nothing.
          Auto layout would: `unavailable` is eleven latin characters and its Chinese form
          is three CJK ones, which in a monospace face is roughly six -- so every column
          holding a token would resize, and a reader comparing two languages would see
          the whole table move.

          Units are `ch`, which in a monospace face is one glyph, and the allowances are
          the wider locale rather than the current one. A CJK glyph is about two `ch`.
          The symbol column takes what is left, because it is the only one whose content
          has no bound.

          **Each allowance includes its cell's padding.** `table-fixed` with
          `box-sizing: border-box` measures the declared width inclusive of padding, so the
          first version -- these widths with no horizontal padding at all -- put every
          right-aligned figure flush against the previous column's, and the header labels
          ran together. The padding is `pl-3` on the numeric columns rather than a
          symmetric `px`, because right-aligned text ends at its own right edge: the gap
          that needs defending is on a cell's *left*, against the column before it. */}
      <colgroup>
        {/* Symbol: no width, so it absorbs whatever the fixed columns leave. */}
        <col />
        <col className="w-[13ch]" /> {/* quantity */}
        <col className="w-[17ch]" /> {/* avg cost */}
        <col className="w-[17ch]" /> {/* last price, or a token */}
        <col className="w-[15ch]" /> {/* as of: a time, an age or a date */}
        <col className="w-[18ch]" /> {/* market value */}
        <col className="w-[24ch]" /> {/* unrealized: a figure and a percentage, or a token */}
        <col className="w-[17ch]" /> {/* weight */}
      </colgroup>
      <thead>
        <tr className="border-b border-border">
          {SORTABLE_LEADING.map((column) => (
            <SortableTh key={column.key} column={column} sort={sort} onSort={toggle} t={t} />
          ))}
          {/* Not sortable: this cell holds a time, an age or a date depending on the
              row, so there is no single ordering it could mean. Price is the column a
              reader sorts to find old data, and the tail grouping already collects
              the rows that have no price at all. */}
          <PlainTh labelKey="board.col.as_of" t={t} />
          {SORTABLE_TRAILING.map((column) => (
            <SortableTh key={column.key} column={column} sort={sort} onSort={toggle} t={t} />
          ))}
          <PlainTh labelKey="board.col.weight" t={t} />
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
            simulated={simulated.has(row.symbol)}
            t={t}
          />
        ))}
      </tbody>
    </table>
  );
}

function Row({
  row,
  base,
  simulated,
  t,
}: {
  row: PositionRow;
  base: string;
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
    <tr
      className={"border-b border-border last:border-0 " + (rowIsGreyed(row) ? "row-stale" : "")}
      title={reason}
    >
      <td className="mono py-1.5 pr-3">
        {row.symbol}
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
      <td className="num py-1.5 pl-3">{fmtMoney(row.avg_cost, row.currency)}</td>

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
        {valued && conversion !== null ? (
          <div className="label mt-0.5 whitespace-nowrap text-fg-stale">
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
            <span className={state === "fresh" ? signClass(row.unrealized) : "text-fg-stale"}>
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

      <td className="num py-1.5 pl-3">{valued ? <WeightBar weight={row.weight} /> : MISSING}</td>
    </tr>
  );
}

/**
 * The direction of money, and the only place hue appears in this table.
 *
 * Zero takes neither colour: it is not a gain and not a loss, and giving it one of them
 * would make a flat position read as a small win. Asked of the *formatted* figure, so
 * "0.000" and "0" agree with what the cell beside it prints.
 *
 * Not symmetric below the displayed precision, and that is the honest description rather
 * than the tidy one: `-0.0001` prints as `-0.00` and is coloured as a loss, while
 * `+0.0001` prints as `+0.00` and is coloured not at all. Left alone -- the sign is what
 * the reader is being shown either way, and the alternative is a second rounding rule
 * here that would have to agree with `fmtSignedMoney` forever. The claim is what was
 * wrong; a docstring asserting an agreement the code does not have is worse than the
 * asymmetry it was covering for.
 */
function signClass(amount: string | null): string {
  if (amount === null) return "";
  const shown = fmtSignedMoney(amount, "").trim();
  if (shown.startsWith("-")) return "text-fg-down";
  return shown === "+0.00" ? "" : "text-fg-up";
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

function PlainTh({ labelKey, t }: { labelKey: string; t: Translate }) {
  return <th className="label py-1 pl-3 text-right font-normal">{t(labelKey)}</th>;
}

function SortableTh({
  column,
  sort,
  onSort,
  t,
}: {
  column: Column;
  sort: { column: SortColumn; direction: SortDirection };
  onSort: (column: SortColumn) => void;
  t: Translate;
}) {
  const active = sort.column === column.key;
  return (
    <th
      className={"label py-1 font-normal " +
        (column.numeric ? "pl-3 text-right" : "pr-3 text-left")}
      aria-sort={active ? (sort.direction === "asc" ? "ascending" : "descending") : "none"}
    >
      <button
        type="button"
        onClick={() => onSort(column.key)}
        className="hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive"
      >
        {t(column.labelKey)}
        {/* A glyph rather than a colour, so the sorted column is identifiable with hue
            removed entirely. aria-sort on the th is what actually announces it. */}
        <span className="ml-1">{active ? (sort.direction === "asc" ? "^" : "v") : ""}</span>
      </button>
    </th>
  );
}
