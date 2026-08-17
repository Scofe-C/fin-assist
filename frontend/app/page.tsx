import { CoverageBanner } from "../components/board/CoverageBanner";
import { HoldingsTable } from "../components/board/HoldingsTable";
import { Kpis } from "../components/board/Kpis";
import { Panel } from "../components/ui/Panel";
import { type Portfolio, timeOfDayUtc } from "../lib/board";
import { translator } from "../lib/i18n";
import { currentLocale } from "../lib/locale";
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
 *   1. every number is framed by its own `as_of`, and an old one degrades in three
 *      steps -- `components/board/HoldingsTable.tsx`
 *   2. an incomplete aggregate says so at the top -- `components/board/CoverageBanner.tsx`
 *
 * `force-dynamic` because `next build` runs with no API reachable, and a page that
 * tries to prerender a fetch fails the Docker build instead of the request.
 */
export const dynamic = "force-dynamic";

export default async function Board() {
  const locale = await currentLocale();
  const t = translator(locale);
  const result = await fetchJson<Portfolio>("/v1/positions");

  // Block 06's failure table: a failed read shows that it failed and **no** cached
  // figures. `fetchJson` returns a value rather than throwing for exactly this reason
  // -- a `catch` is where a zero gets rendered.
  //
  // Two failures, not one. Status 0 is "the request never got a status" -- refused,
  // DNS, the container down. Any other status is an API that answered and declined,
  // and the one that will actually happen is the 422 for a ledger holding a
  // transaction kind with no folding rule. Telling somebody the API is unreachable
  // when it is running and has just explained itself sends them to restart a
  // container instead of reading the sentence underneath.
  if (!result.ok) {
    return (
      <Panel title={t("board.heading")}>
        <p className="text-secondary text-sm">
          {t(result.status === 0 ? "common.unreachable" : "common.api_error")}
        </p>
        <p className="text-muted mono mt-1 text-xs">
          {result.status === 0 ? result.detail : `${result.status} ${result.detail}`}
        </p>
      </Panel>
    );
  }

  const portfolio = result.data;

  if (portfolio.positions.length === 0) {
    return (
      <Panel title={t("board.heading")}>
        <p className="text-foreground text-sm">{t("board.empty.title")}</p>
        <p className="text-secondary mt-1 text-sm">{t("board.empty.body")}</p>
      </Panel>
    );
  }

  return (
    <div className="space-y-4">
      <Panel
        title={t("board.heading")}
        meta={portfolio.as_of === null ? null : t("board.as_of", { at: timeOfDayUtc(portfolio.as_of) })}
      >
        <Kpis portfolio={portfolio} t={t} />
      </Panel>

      <CoverageBanner portfolio={portfolio} t={t} />

      <Panel
        title={t("board.holdings")}
        meta={t("board.holdings.count", { count: portfolio.positions.length })}
      >
        <HoldingsTable portfolio={portfolio} t={t} />
      </Panel>
    </div>
  );
}
