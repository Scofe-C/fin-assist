import { AutoRefresh } from "../components/shell/AutoRefresh";
import { AllocationBar } from "../components/board/AllocationBar";
import { AsOfEnvelope } from "../components/board/AsOfEnvelope";
import { ContributionBars } from "../components/board/ContributionBars";
import { PnlChart, type Pnl } from "../components/board/PnlChart";
import { PnlScope } from "../components/board/PnlScope";
import { CoverageBanner } from "../components/board/CoverageBanner";
import { FoldFailure } from "../components/board/FoldFailure";
import { Kpis } from "../components/board/Kpis";
import { SimulatedBanner } from "../components/board/SimulatedBanner";
import { AppShell } from "../components/shell/AppShell";
import { ChatRail } from "../components/shell/ChatRail";
import { ScopeSwitcher } from "../components/shell/ScopeSwitcher";
import { Panel } from "../components/ui/Panel";
import { REFRESH_SECONDS, scopeName } from "../lib/board";
import { translator } from "../lib/i18n";
import { currentLocale } from "../lib/locale";
import { collapsedPanels } from "../lib/panels-server";
import { basisKey, parseRange, parseSymbol, pnlHref, showsContribution } from "../lib/pnl-view";
import { fetchJson } from "../lib/server/api";
import { readPortfolio } from "../lib/server/portfolio";

/**
 * `/` -- the portfolio overview. What am I worth, what changed, and how much of it can I
 * trust -- in that order, and it answers the third even when it cannot answer the first two.
 *
 * A server component that fetches directly, with no route handler in between. Block
 * 06 section 1: Server Components server-side fetch, so there is no CORS, no preflight and
 * no token in the browser. `/chat` has a route handler only because SSE has to be
 * piped to a client component; a read needs nothing of the sort.
 *
 * ## The holdings table is not here, and that is the spec rather than an omission
 *
 * `page-portfolio.md`'s layout is fixed -- KPI row, coverage banner, then charts -- and
 * contains no holdings table. The table was here because this was the only page; it is
 * `/holdings` now, which is also what lets the nav rail carry links at all.
 *
 * The three chart blocks are here now. Allocation is v1 because it needs no market at
 * all; the P&L baseline and the contribution bars are v2 and were blocked on `daily_bar`
 * holding a single seeded row until Unit 19 backfilled three years. All three read a
 * decimal string and none of them holds a number: the geometry is `lib/money.ts`.
 *
 * What it does have is the allocation block, which is the one chart in this page's v1:
 * `page-portfolio.md` puts it there because allocation by **cost basis** needs no market at
 * all, so it renders while the two market-dependent KPIs read `unavailable`. The P&L
 * baseline and the contribution bars are v2 and wait on `daily_bar`.
 *
 * What stays is the pair of display rules that do not need a row: an incomplete aggregate
 * says so at the top (`CoverageBanner`), and the two market-dependent KPIs take the dashed
 * `unavailable` treatment rather than disappearing (`Kpis`). The per-row half of the first
 * rule lives with the rows.
 *
 * `force-dynamic` because `next build` runs with no API reachable, and a page that
 * tries to prerender a fetch fails the Docker build instead of the request.
 */
export const dynamic = "force-dynamic";

export default async function Board({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);
  const collapsed = await collapsedPanels();
  // Two reads, in a fixed order and under three rules, shared with `/holdings`:
  // `lib/server/portfolio.ts` owns them.
  const params = await searchParams;
  const { accounts, scope, result } = await readPortfolio(params.account);
  const range = parseRange(params);
  const subject = parseSymbol(params);

  // Block 06's failure table: a failed read shows that it failed and **no** cached
  // figures. `fetchJson` returns a value rather than throwing for exactly this reason
  // -- a `catch` is where a zero gets rendered.
  //
  // Three failures, not one, and the third is a different *kind* of thing.
  //
  // Status 0 is "the request never got a status" -- refused, DNS, the container down.
  // A 422 is the ledger fold meeting a transaction kind it has no rule for, and
  // FRONTEND_BRIEF.md section 6 makes that a **full-page replacement** rather than a
  // banner: when the fold stops there is nothing to annotate, and a summary of a ledger
  // that would not fold would show figures the ledger does not support. Anything else is
  // an API that answered and declined for a reason we have not seen before.
  //
  // Telling somebody the API is unreachable when it is running and has just explained
  // itself sends them to restart a container instead of reading the sentence
  // underneath.
  const switcher = <ScopeSwitcher accounts={accounts} current={scope} t={t} />;
  // Every branch below returns through this, so the rail and the chat panel are present
  // on the failure pages too. That is deliberate: the fold-failure page keeps the scope
  // switcher because a reader who cannot fold one account reaches for it to find out
  // which account the unfoldable transaction is in.
  const shell = (content: React.ReactNode) => (
    <AppShell
      accounts={accounts}
      scope={scope}
      active="board"
      collapsed={collapsed}
      chat={<ChatRail scope={scope} accounts={accounts} locale={locale} />}
      t={t}
    >
      {/* Inside the shell so every return path gets it -- the empty state and the two
          failure branches are exactly the renders somebody leaves open. */}
      <AutoRefresh seconds={REFRESH_SECONDS} />
      {content}
    </AppShell>
  );
  const heading = scopeName(scope, accounts) ?? t("scope.all");

  if (!result.ok) {
    if (result.status === 422) {
      return shell(<FoldFailure detail={result.detail} switcher={switcher} t={t} />);
    }
    return shell(
      <Panel title={heading} meta={switcher}>
        <p className="text-sm text-fg-muted">
          {t(result.status === 0 ? "common.unreachable" : "common.api_error")}
        </p>
        <p className="mono mt-1 text-xs text-fg-subtle">
          {result.status === 0 ? result.detail : `${result.status} ${result.detail}`}
        </p>
      </Panel>
    );
  }

  const portfolio = result.data;

  if (portfolio.positions.length === 0) {
    return shell(
      <Panel title={heading} meta={switcher}>
        {/* An account with nothing in it is not an empty ledger, and sending somebody to
            the seed script would be wrong -- their other accounts have holdings. Two
            sentences, because the fix differs. */}
        <p className="text-sm text-fg">
          {t(scope === null ? "board.empty.title" : "board.empty.scope.title")}
        </p>
        <p className="mt-1 text-sm text-fg-muted">
          {t(scope === null ? "board.empty.body" : "board.empty.scope.body")}
        </p>
      </Panel>
    );
  }

  // Read after the portfolio's own refusals, so a 422 over an unfoldable transaction
  // replaces the page before this endpoint is asked the same question and refuses too.
  const pnlResult = await fetchJson<Pnl>(
    `/v1/pnl?range=${range}` +
      (scope === null ? "" : `&account=${scope}`) +
      // Passed through unvalidated on purpose: an unknown symbol is the backend's to
      // refuse by name, because narrowing it here would have to guess between "never
      // existed" and "held in another account" -- two answers that send a reader to two
      // different places.
      (subject === null ? "" : `&symbol=${encodeURIComponent(subject)}`)
  );
  const pnl: Pnl | null = pnlResult.ok ? pnlResult.data : null;

  return shell(
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {/* The rail carries the switcher on wide screens; this one is what a narrow
            viewport has, since the rail is hidden below 1024. Not a duplicate control --
            the same links, rendered where they are reachable. */}
        <div className="lg:hidden">{switcher}</div>
        <AsOfEnvelope portfolio={portfolio} t={t} />
      </div>

      <Panel title={heading}>
        <Kpis portfolio={portfolio} t={t} />
      </Panel>

      <CoverageBanner portfolio={portfolio} t={t} />
      <SimulatedBanner portfolio={portfolio} t={t} />

      {/* Last in the fixed order, and the only chart this page can have today: allocation by
          cost basis is a fold over the ledger, so it survives the partial coverage that
          withholds the two KPIs above it. The two market-dependent charts -- unrealised P&L
          over a baseline, and the diverging contribution bars -- need `daily_bar`, which
          holds one seeded row. */}
      <Panel title={t("board.allocation")} meta={t("board.allocation.basis")}>
        <AllocationBar portfolio={portfolio} t={t} />
      </Panel>

      {/* The two blocks that needed daily history, which arrived with Alpaca in Unit 19.
          One read serves both: the line is the window's shape and the bars are its
          per-instrument decomposition, so two endpoints would be two folds of one ledger
          over the same days and the first question a reader would ask is why the bars do
          not add up to the line.

          A failed P&L read is **not** a failed page. The KPI row and the allocation block
          above it are computed from a different endpoint, and hiding them because a chart
          could not be drawn would take away the figures that were available. */}
      {pnl === null ? (
        <Panel title={t("board.pnl")}>
          <p className="text-sm text-fg-muted">{t("board.pnl.unreachable")}</p>
        </Panel>
      ) : (
        <>
          <Panel
            title={t("board.pnl")}
            meta={pnl.symbol === null ? t(basisKey(pnl)) : pnl.symbol}
          >
            {/* The subject control is above the chart rather than in the panel header,
                because it wraps to as many lines as the holding count needs and a header
                is one row. Its options come from the positions already read, so it can
                never offer a symbol this portfolio does not hold. */}
            <div className="mb-3">
              <PnlScope
                symbols={portfolio.positions.map((row) => row.symbol)}
                active={pnl.symbol}
                hrefFor={(value) => pnlHref("/", scope, range, value)}
                t={t}
              />
            </div>
            <PnlChart
              pnl={pnl}
              range={range}
              hrefFor={(value) => pnlHref("/", scope, value, subject)}
              t={t}
            />
          </Panel>
          {showsContribution(pnl) ? (
            <Panel title={t("board.contribution")} meta={t("board.contribution.basis")}>
              <ContributionBars pnl={pnl} t={t} />
            </Panel>
          ) : null}
        </>
      )}

    </div>
  );
}
