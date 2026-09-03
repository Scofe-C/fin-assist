import Link from "next/link";

import { FoldFailure } from "../../../components/board/FoldFailure";
import { PnlChart } from "../../../components/board/PnlChart";
import { PositionFacts } from "../../../components/board/PositionFacts";
import { TxnTable } from "../../../components/board/TxnTable";
import { buttonClass } from "../../../components/primitives/Button";
import { StatusToken } from "../../../components/primitives/StatusToken";
import { AppShell } from "../../../components/shell/AppShell";
import { ChatRail } from "../../../components/shell/ChatRail";
import { ScopeSwitcher } from "../../../components/shell/ScopeSwitcher";
import { Panel } from "../../../components/ui/Panel";
import type { Pnl } from "../../../components/board/PnlChart";
import {
  absentValueToken,
  priceAsOfLabel,
  rowState,
  scopeHref,
  staleLabelKey,
  type PositionRow,
} from "../../../lib/board";
import {
  HOLDINGS_PATH,
  costBaseline,
  holdingUnavailableKey,
  inactiveNoticeKey,
  offendingRows,
  type TxnList,
} from "../../../lib/holding-view";
import {
  outcomeKey,
  parseOutcome,
  wroteCorrection,
} from "../../../lib/reverse-form";
import { translator } from "../../../lib/i18n";
import { currentLocale } from "../../../lib/locale";
import { collapsedPanels } from "../../../lib/panels-server";
import { ageParts } from "../../../lib/money";
import { pnlHref, parseRange } from "../../../lib/pnl-view";
import { fetchJson } from "../../../lib/server/api";
import { PriceChart } from "../../../components/board/PriceChart";
import type { Bars } from "../../../lib/holding-view";
import { readHolding } from "../../../lib/server/holding";

/**
 * `/holdings/[symbol]` -- everything the ledger and the feed know about one instrument.
 * `page-holding-detail.md`.
 *
 * ## Why this page unblocks two things it does not itself contain
 *
 * Unit 15 deliberately left the holdings row un-navigable and not a tab stop, because "a link
 * to a route that is not built is worse than no link -- a reader cannot tell a missing page
 * from a broken one", and a single tab stop whose activation does nothing is the same lie for
 * a screen reader. Both land here, with the destination.
 *
 * ## Two reads, and the second one answers when the first refuses
 *
 * The spec's acceptance criterion 2 is the whole reason: a `transfer_in` row must be visible
 * on the transaction table *while the figures above it are replaced by the fold failure*. So
 * `/v1/holdings/{symbol}` and `/v1/txn?symbol=` are independent, issued in parallel, and the
 * 422 branch below still renders the table. One fetch serving both would take the explanation
 * down with the symptom.
 *
 * ## Two series, one block
 *
 * The price chart the spec asks for, with the P&L series as a disclosure inside it rather
 * than as a second panel beside it. Why they are one block, and the scope difference the
 * arrangement owes a sentence, are beside the markup.
 *
 * ## One block the spec has and this page does not
 *
 * **Related alerts**, which reads `GET /v1/alerts?instrument=` -- v3 in the spec's own
 * table, and Unit 18's. Not mocked, per `page-alerts.md`'s rule about not shipping a mocked
 * version of a page whose endpoint is absent.
 *
 * `force-dynamic` because `next build` runs with no API reachable.
 */
export const dynamic = "force-dynamic";

export default async function HoldingDetail({
  params,
  searchParams,
}: {
  params: Promise<{ symbol: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);
  const collapsed = await collapsedPanels();
  const { symbol: raw } = await params;
  const query = await searchParams;
  // Next gives the segment already percent-decoded, so `6098.HK` and a symbol with a slash in
  // it arrive as they were typed. It is passed on unvalidated for the reason `parseSymbol`
  // records: a subject is what the figures are *about*, so an unrecognised one is refused by
  // name rather than quietly widened to something else.
  const symbol = decodeURIComponent(raw);
  const { accounts, scope, holding, txns } = await readHolding(symbol, query.account);
  const range = parseRange(query);
  const path = `${HOLDINGS_PATH}/${encodeURIComponent(symbol)}`;
  // What the last correction did, if the reader has just made one. In the URL rather than
  // in state, so it survives the server action's redirect and needs no client JavaScript.
  const corrected = parseOutcome(query);

  const switcher = <ScopeSwitcher accounts={accounts} current={scope} t={t} basePath={path} />;
  const shell = (content: React.ReactNode) => (
    <AppShell
      accounts={accounts}
      scope={scope}
      active="holdings"
      collapsed={collapsed}
      chat={<ChatRail scope={scope} accounts={accounts} locale={locale} />}
      t={t}
    >
      <div className="space-y-4">
        <BackLink scope={scope} t={t} />
        {content}
      </div>
    </AppShell>
  );

  // The fold failed, so there are no figures -- and the table that explains why still has
  // them. Acceptance criterion 2, and the reason the two reads are independent.
  if (!holding.ok && holding.status === 422) {
    return shell(
      <>
        <FoldFailure detail={holding.detail} switcher={switcher} t={t} />
        <LedgerPanel
          symbol={symbol}
          txns={txns}
          accounts={accounts}
          scope={scope}
          outcome={corrected}
          t={t}
          blaming
        />
      </>
    );
  }

  if (!holding.ok) {
    return shell(
      <Panel title={symbol} meta={switcher}>
        <p className="text-sm text-fg-muted">
          {t(holding.status === 0 ? "common.unreachable" : "common.api_error")}
        </p>
        <p className="mono mt-1 text-xs text-fg-subtle">
          {holding.status === 0 ? holding.detail : `${holding.status} ${holding.detail}`}
        </p>
      </Panel>
    );
  }

  const data = holding.data;

  // Not found, and *which* not-found. `unknown_symbol` is a symbol this deployment has never
  // had -- a typo or a data defect. `not_held_in_scope` is one that exists and is held
  // somewhere else, which is a question for the account switcher, so the switcher is what
  // this branch keeps.
  if (!data.available || data.position === null) {
    return shell(
      <Panel title={data.symbol ?? symbol} meta={switcher}>
        <p className="text-sm text-fg">
          {t(holdingUnavailableKey(data.unavailable_kind), {
            symbol: data.symbol ?? symbol,
          })}
        </p>
        {/* The backend's diagnostic, in a `title` rather than on the page: it is English
            prose in a Chinese UI and nothing parses it, which is the rule `PositionRowOut`'s
            `unavailable_reason` already follows. */}
        <p className="mt-2 text-sm text-fg-muted" title={data.unavailable_reason ?? undefined}>
          {t("holding.unavailable.hint")}
        </p>
        <p className="mt-3">
          <Link className={buttonClass("secondary")} href={scopeHref(HOLDINGS_PATH, scope)}>
            {t("holding.back")}
          </Link>
        </p>
      </Panel>
    );
  }

  const row = data.position;
  const priceAt = priceAsOfLabel(row);
  const pnl = await fetchJson<Pnl>(
    `/v1/pnl?range=${range}&symbol=${encodeURIComponent(row.symbol)}` +
      (scope === null ? "" : `&account=${scope}`)
  );

  // No `account` on this one, and its absence is the endpoint's design rather than an
  // omission: a price is a fact about the instrument, so a scoped price series would imply
  // the prices differ per account. The scope belongs on the reads above, which are about a
  // holding.
  const bars = await fetchJson<Bars>(
    `/v1/bars/${encodeURIComponent(row.symbol)}?range=${range}`
  );
  // Read off the ledger the page already has. A split inside the window makes the
  // post-split average incomparable with the prices before it, so the *baseline* is
  // withheld and the chart still draws.
  const baseline = costBaseline({
    avgCost: row.avg_cost,
    quantity: row.quantity,
    txns: txns.ok ? txns.data.txns : [],
    from: bars.ok && bars.data.points.length > 0 ? bars.data.points[0].day : null,
  });

  return shell(
    <div className="space-y-4">
      {/* The data-state chip is the first thing on the page and above the fold without
          scrolling, per acceptance criterion 6: the most common reason to arrive here is a
          symbol linked from a coverage banner, so the state is what the reader came for. */}
      <Panel
        title={row.symbol}
        meta={
          <div className="flex flex-wrap items-center justify-end gap-2">
            <StateChip row={row} t={t} />
            <div className="lg:hidden">{switcher}</div>
          </div>
        }
      >
        <div className="space-y-1">
          {/* Above the identity line, because it changes what the figures below mean:
              they are still correct and they stop moving. Structural rather than hue --
              on this page the red/green pair is the direction of money, and the state of
              a feed is not. `holding-view.inactiveNoticeKey` owns the condition, because
              `vitest.config.ts` is node-only and a ternary here has no possible test. */}
          {inactiveNoticeKey(data.instrument_active) === null ? null : (
            <p className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted" role="status">
              {t(inactiveNoticeKey(data.instrument_active) as string)}
            </p>
          )}
          {data.name === null ? null : <p className="text-sm text-fg">{data.name}</p>}
          <p className="label">
            {t("holding.identity", {
              exchange: row.exchange,
              currency: row.currency,
              asset_class: data.asset_class ?? "",
            })}
            {/* This row's own price time, not `data.as_of`. That field is the whole
                portfolio's envelope -- the oldest price behind any holding -- so printing
                it here dated a single instrument by some other instrument's quote. And it
                goes through `priceAsOfLabel` rather than `timestampUtc`, because a settled
                close carries `23:59:59` of its own session and rendering that as a time is
                indistinguishable from a price thirty seconds old. */}
            {priceAt === null ? null : ` - ${t("holding.as_of", { at: priceAt })}`}
          </p>
        </div>
      </Panel>

      <Panel title={t("holding.facts")}>
        <PositionFacts row={row} currency={data.base_currency} t={t} />
      </Panel>

      {/* One block for both series, and the P&L one is a disclosure inside it.

          They shipped as two stacked panels and a reader asked why both were there. The
          answer is that usually there is no why: on a holding whose quantity did not move
          inside the window, unrealised P&L is quantity times (price minus average cost) --
          an affine transform of the price, so the two are the same curve against a
          different axis, point for point. Measured against the demo ledger at the default
          `1M` range, 12 of 16 holdings are literally the same picture. The four that are
          not are the ones the second series exists for: two have transactions inside the
          window, two are closed positions where unrealised is a flat zero and only the
          price says anything, and one is priced in EUR against a base-currency P&L
          converted at each day's rate.

          A native `<details open>` rather than a cookie or a URL parameter. The ask was to
          be able to close it, not to be remembered closing it, and a disclosure that needs
          a round trip to open is a worse answer than the element the platform already has.
          It also keeps this page's promise of no client JavaScript outside the named
          islands.

          The sentence under the summary is owed rather than decorative: the two series
          answer to different scopes -- `/v1/pnl` is narrowed by `?account=` and `/v1/bars`
          deliberately is not -- and putting them under one heading is exactly what stops a
          reader noticing. */}
      <Panel title={t("holding.price")}>
        {bars.ok ? (
          <PriceChart
            bars={bars.data}
            baseline={baseline}
            range={range}
            hrefFor={(value) => pnlHref(path, scope, value)}
            t={t}
          />
        ) : (
          <p className="text-sm text-fg-muted">{t("holding.price.unreachable")}</p>
        )}

        <details open className="mt-4 border-t border-rule pt-3">
          {/* `buttonClass` and not the `label` utility. Rendered as a label it was 11px
              uppercase mono in the muted ink every panel title on this page wears, so the
              one affordance for collapsing a chart read as a second heading -- which is the
              defect the commit before this one was entirely about, one element over.

              The native marker goes with it: `<summary>` carries its own expanded state for
              a screen reader whether or not a triangle is drawn, and `buttonClass`'s
              `inline-flex` would have suppressed the marker anyway by taking the element
              off `display: list-item`. */}
          <summary className={buttonClass("secondary", "w-fit list-none")}>
            {t("holding.pnl")}
          </summary>
          <p className="mt-1 text-xs text-fg-muted">{t("holding.pnl.scope")}</p>
          <div className="mt-2">
            {pnl.ok ? (
              <PnlChart
                pnl={pnl.data}
                range={range}
                // One range control for the block. Both charts read the same `?range=`, so
                // the second copy was the same choice offered twice.
                showRange={false}
                // `symbol` is null here because it is already in the path. Passing it would
                // put the subject in the URL twice, and the two copies could then disagree.
                hrefFor={(value) => pnlHref(path, scope, value)}
                t={t}
              />
            ) : (
              <p className="text-sm text-fg-muted">{t("board.pnl.unreachable")}</p>
            )}
          </div>
        </details>
      </Panel>

      <LedgerPanel
        symbol={row.symbol}
        txns={txns}
        accounts={accounts}
        scope={scope}
        outcome={corrected}
        t={t}
        blaming={false}
      />
    </div>
  );
}

/**
 * The ledger block, rendered identically in the fold-failure branch and the ordinary one.
 *
 * One component because it must be the same table in both: rendering a reduced version under
 * a fold failure would be exactly the "hide the cause, show the symptom" the spec forbids.
 * What differs is a single sentence naming how many rows stopped the fold, and only when it
 * did -- above the table, because a reader who has just met the replacement needs the pointer
 * before the chronology rather than after it.
 */
function LedgerPanel({
  symbol,
  txns,
  accounts,
  scope,
  outcome,
  t,
  blaming,
}: {
  symbol: string;
  txns: Awaited<ReturnType<typeof readHolding>>["txns"];
  accounts: Awaited<ReturnType<typeof readHolding>>["accounts"];
  scope: number | null;
  /** What the last correction did, from the URL, or `null` if there has not been one. */
  outcome: string | null;
  t: ReturnType<typeof translator>;
  blaming: boolean;
}) {
  if (!txns.ok) {
    return (
      <Panel title={t("txn.title")}>
        <p className="text-sm text-fg-muted">
          {t(txns.status === 0 ? "common.unreachable" : "common.api_error")}
        </p>
      </Panel>
    );
  }
  const list: TxnList = txns.data;
  if (!list.available) {
    return (
      <Panel title={t("txn.title")}>
        {/* The same two refusals, and never an empty list: "this holding's ledger is empty"
            is false for a symbol held in another account. */}
        <p className="text-sm text-fg-muted">
          {t(holdingUnavailableKey(list.unavailable_kind), { symbol: list.symbol ?? symbol })}
        </p>
      </Panel>
    );
  }

  const offending = offendingRows(list.txns);
  return (
    <Panel title={t("txn.title")} meta={t("txn.count", { count: list.txns.length })}>
      {blaming && offending.length > 0 ? (
        <p className="mb-2 text-sm text-fg">
          {/* No count in the sentence, deliberately. `{count} of the rows below have` reads
              wrong at exactly one row, the translator has no pluralisation, and the count
              adds little when every offending row carries a visible flag. `offendingRows`
              still counts rather than finds, so nothing here implies that fixing the first
              row is enough. */}
          {t("txn.blame", { symbol })}
        </p>
      ) : null}
      {outcome === null ? null : (
        /* Above the table, because the table is what the sentence is about, and the
           figures it refers to are further up still. Weight rather than hue: a correction
           is not a gain or a loss, and the red/green pair means only that. */
        <p
          className={`mb-2 text-sm ${wroteCorrection(outcome) ? "text-fg" : "text-fg-muted"}`}
        >
          {t(outcomeKey(outcome))}
        </p>
      )}
      <TxnTable
        txns={list.txns}
        accounts={accounts}
        scope={scope}
        symbol={symbol}
        t={t}
      />
    </Panel>
  );
}

/**
 * The header chip: one of the five renderings, as a token and never a sentence.
 *
 * `page-holding-detail.md` lists `fresh` / `47m old` / `unavailable` / `no price` / `no FX
 * rate`, which is exactly `board.rowState`'s five answers -- so this reads that rather than
 * `freshness`, whose four states do not include the one that matters most here: a current
 * price in a currency with no rate, where every base-currency figure below is withheld and
 * nothing about the price explains it.
 *
 * A `stale` row gets the **age** rather than the word, because the age is the fact and the
 * word is a category. That is the same choice `asOfKind` makes for the table's As-of column,
 * and `staleLabelKey` covers the case with no age at all -- a settled close is dated rather
 * than aged, so there are no seconds to state.
 */
function StateChip({
  row,
  t,
}: {
  row: PositionRow;
  t: ReturnType<typeof translator>;
}) {
  // The three states with no figure share their token mapping with `PositionFacts`, so it
  // comes from `board.absentValueToken` rather than being spelled out twice.
  const token = absentValueToken(row);
  if (token !== null) {
    return <StatusToken kind={token} t={t} title={row.unavailable_reason ?? undefined} />;
  }
  if (rowState(row) === "fresh") {
    return <span className="token">{t("holdings.state.fresh")}</span>;
  }
  // Stale, and therefore priced: the **age** rather than the word, because the age is the
  // fact and the word is a category. `staleLabelKey` covers the case with no age at all -- a
  // settled close is dated rather than aged, so there are no seconds to state.
  const age = ageParts(row.price_age_seconds);
  return age === null ? (
    <span className="token">{t(staleLabelKey(row))}</span>
  ) : (
    <StatusToken
      kind="age"
      age={t(`token.age.${age.unit}`, { n: age.n })}
      t={t}
      title={row.unavailable_reason ?? undefined}
    />
  );
}

/**
 * The breadcrumb, carrying the scope the reader arrived under.
 *
 * Deliberately different wording from the button on the not-found branch, which is the same
 * destination and a different job: this is a small persistent trail present in every state,
 * that is the primary action on a page with nothing else to do. Two controls reading the same
 * words within one screen is a reader wondering whether they differ.
 */
function BackLink({ scope, t }: { scope: number | null; t: ReturnType<typeof translator> }) {
  return (
    <Link className="label hover:text-fg underline" href={scopeHref(HOLDINGS_PATH, scope)}>
      {t("holding.breadcrumb")}
    </Link>
  );
}
