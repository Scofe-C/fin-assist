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
import { HOLDINGS_PATH, costBaseline, holdingUnavailableKey, offendingRows, type TxnList } from "../../../lib/holding-view";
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
 * ## The chart is the unrealised P&L series, and it is not the chart the spec asks for
 *
 * `page-holding-detail.md` wants a **price** chart with the baseline at average cost and
 * transaction markers on the time axis. That needs a bars endpoint, which does not exist --
 * the spec's own dependency table lists no endpoint for it. What is rendered instead is
 * `GET /v1/pnl?symbol=`, which Unit 21 built and which is a real, verified series about
 * exactly this instrument. It is labelled as what it is rather than dropped into the slot the
 * price chart would occupy: substituting one chart for another under the same heading is the
 * quiet kind of wrong this project does not do, and the amendment is written into the page
 * spec rather than only here.
 *
 * ## Two blocks the spec has and this page does not
 *
 * The price chart, above. And **related alerts**, which reads `GET /v1/alerts?instrument=` --
 * v3 in the spec's own table, and Unit 18's. Neither is mocked, per `page-alerts.md`'s rule
 * about not shipping a mocked version of a page whose endpoint is absent.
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

      {/* The price chart the page spec asked for, which had no endpoint until Unit 55.
          It sits above the P&L series rather than replacing it: the two answer different
          questions, and a price with a cost baseline is not the unrealised series drawn
          differently. */}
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
      </Panel>

      {/* Labelled `holding.pnl` and not `holding.price`: this is the unrealised P&L series
          for this instrument, which is the other chart and stays its own. */}
      <Panel title={t("holding.pnl")}>
        {pnl.ok ? (
          <PnlChart
            pnl={pnl.data}
            range={range}
            // `symbol` is null here because it is already in the path. Passing it would put
            // the subject in the URL twice, and the two copies could then disagree.
            hrefFor={(value) => pnlHref(path, scope, value)}
            t={t}
          />
        ) : (
          <p className="text-sm text-fg-muted">{t("board.pnl.unreachable")}</p>
        )}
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
