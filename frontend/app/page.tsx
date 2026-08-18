import { CoverageBanner } from "../components/board/CoverageBanner";
import { HoldingCards } from "../components/board/HoldingCards";
import { HoldingsTable } from "../components/board/HoldingsTable";
import { Kpis } from "../components/board/Kpis";
import { AppShell } from "../components/shell/AppShell";
import { ChatRail } from "../components/shell/ChatRail";
import { ScopeSwitcher } from "../components/shell/ScopeSwitcher";
import { Panel } from "../components/ui/Panel";
import {
  anySimulated,
  scopeFromParam,
  scopeName,
  timestampUtc,
  type Account,
  type Portfolio,
} from "../lib/board";
import { catalogue, translator } from "../lib/i18n";
import { currentLocale } from "../lib/locale";
import { collapsedPanels } from "../lib/panels-server";
import { fetchJson } from "../lib/server/api";

/**
 * `/` -- the board. What is held, and what it is worth.
 *
 * A server component that fetches directly, with no route handler in between. Block
 * 06 section 1: Server Components server-side fetch, so there is no CORS, no preflight and
 * no token in the browser. `/chat` has a route handler only because SSE has to be
 * piped to a client component; a read needs nothing of the sort.
 *
 * Two display rules land here and neither is decoration:
 *   1. every number is framed by its own `as_of`, and an old one degrades through
 *      five renderings -- `components/board/HoldingsTable.tsx`
 *   2. an incomplete aggregate says so at the top -- `components/board/CoverageBanner.tsx`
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

  // The accounts are read first and separately, because the switcher has to be drawable
  // even when the portfolio read is refusing -- a 422 over an unfoldable transaction is
  // exactly when somebody wants to change scope to find out which account it is in.
  //
  // An accounts read that fails is not fatal: the switcher disappears and the combined
  // view still renders. That is the failing-open direction here, because the scope is a
  // filter and its absence means "everything" rather than "nothing".
  const collapsed = await collapsedPanels();
  const accountsResult = await fetchJson<Account[]>("/v1/accounts");
  const accounts = accountsResult.ok ? accountsResult.data : [];
  const scope = scopeFromParam((await searchParams).account, accounts);

  const result = await fetchJson<Portfolio>(
    scope === null ? "/v1/positions" : `/v1/positions?account=${scope}`,
  );

  // Block 06's failure table: a failed read shows that it failed and **no** cached
  // figures. `fetchJson` returns a value rather than throwing for exactly this reason
  // -- a `catch` is where a zero gets rendered.
  //
  // Three failures, not one, and the third is a different *kind* of thing.
  //
  // Status 0 is "the request never got a status" -- refused, DNS, the container down.
  // A 422 is the ledger fold meeting a transaction kind it has no rule for, and
  // FRONTEND_BRIEF.md section 6 makes that a **full-page replacement** rather than a
  // banner: when the fold stops there is no table to annotate, and rendering a
  // shortened holdings list would show less than the ledger describes. Anything else
  // is an API that answered and declined for a reason we have not seen before.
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

  return shell(
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {/* The rail carries the switcher on wide screens; this one is what a narrow
            viewport has, since the rail is hidden below 1024. Not a duplicate control --
            the same links, rendered where they are reachable. */}
        <div className="lg:hidden">{switcher}</div>
        <span className="label">
          {portfolio.as_of === null
            ? null
            : t("board.as_of", { at: timestampUtc(portfolio.as_of) })}
        </span>
      </div>

      <Panel title={heading}>
        <Kpis portfolio={portfolio} t={t} />
      </Panel>

      <CoverageBanner portfolio={portfolio} t={t} />

      {/* A page-level statement, because the per-row chips are not enough on their own:
          a reader scanning nine of them does not conclude "every figure here is a
          fixture", which is what was true of this page for its whole existence until
          the provenance unit. `STREAM_SOURCE` defaults to `replay`, so this is the
          state a fresh clone is in -- the normal case, not an edge one.

          Same shape as CoverageBanner: a left rule and no fill. It is not an error and
          hue is reserved for the direction of money. */}
      {anySimulated(portfolio) ? (
        <p className="border-l-2 border-fg-stale py-1 pl-3 text-sm text-fg-muted">
          {t("board.simulated.banner", {
            symbols: portfolio.data_quality.simulated.join(", "),
          })}
        </p>
      ) : null}

      <Panel
        title={t("board.holdings")}
        meta={t("board.holdings.count", { count: portfolio.positions.length })}
      >
        {/* Cards below 768 and the table above it, per FRONTEND_BRIEF.md section 7. A
            viewport query rather than the container query the table's own columns use, and
            the difference is deliberate: how many columns fit is a question about the space
            the table has, while table-versus-cards is a question about the device -- the
            brief puts the second at 768 along with the single column and the tab bar.

            Both are in the markup and one is hidden, which duplicates ten rows of HTML. At
            ten rows that is cheaper than shipping JavaScript to measure the viewport and
            flashing the wrong layout first; at several hundred it would not be, and the
            page that has to care is `/holdings`.

            The catalogue rather than a translator: the table is a client component, for the
            sort, and a function does not cross that boundary. */}
        <div className="md:hidden">
          <HoldingCards portfolio={portfolio} messages={catalogue(locale)} />
        </div>
        <div className="hidden md:block">
          <HoldingsTable portfolio={portfolio} messages={catalogue(locale)} />
        </div>
      </Panel>
    </div>
  );
}

/**
 * The fold failure, as a replacement for the whole page.
 *
 * Never a partial holdings list. `domain/ledger` refuses `fee`, `transfer_in`,
 * `transfer_out` and a reversing row rather than skipping them, because skipping one
 * would understate what the user owns -- the one place "missing treated as zero"
 * directly falsifies a holding. The page has to be as loud about that as the fold was.
 *
 * The problem detail is the backend's own sentence and is printed **verbatim,
 * unparsed**. It names the kind, the instrument id and the trade date.
 *
 * `page-holdings.md` also asks this state to name the transaction id and link to the
 * transaction, and neither is possible: `domain/types.Txn` deliberately carries no id
 * -- its docstring says the id is "provenance for a human reading the table" while a
 * fold needs only `is_reversal` -- and there is no `/v1/txn` endpoint to link to. The
 * spec line is wrong rather than unimplemented.
 */
function FoldFailure({
  detail,
  switcher,
  t,
}: {
  detail: string;
  switcher: React.ReactNode;
  t: ReturnType<typeof translator>;
}) {
  return (
    <div className="mx-auto max-w-2xl py-8">
      {/* The switcher survives this state deliberately: the transaction with no folding
          rule is in exactly one account, and narrowing the scope is how a person finds
          out which. A replacement that removed the only control that could answer the
          question would be a dead end. */}
      <div className="mb-4">{switcher}</div>
      <h1 className="text-lg text-fg">{t("board.fold_failure.title")}</h1>
      <p className="mt-2 text-sm text-fg-muted">{t("board.fold_failure.body")}</p>
      {/* The intro sits before the evidence and the remedy after it, so the order is
          carried by the structure. The copy used to say the transaction was named
          "below" and render it above -- a word describing a layout it did not control. */}
      <p className="mt-4 text-sm text-fg-muted">{t("board.fold_failure.detail")}</p>
      {/* Left rule, no fill: this is the ledger explaining itself, not an alert. */}
      <p className="mono mt-1 border-l-2 border-fg-stale pl-3 text-xs text-fg">{detail}</p>
      <p className="mt-4 text-sm text-fg-muted">{t("board.fold_failure.next")}</p>
    </div>
  );
}
