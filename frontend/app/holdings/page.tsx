import { AutoRefresh } from "../../components/shell/AutoRefresh";
import Link from "next/link";

import { AsOfEnvelope } from "../../components/board/AsOfEnvelope";
import { CoverageBanner } from "../../components/board/CoverageBanner";
import { FoldFailure } from "../../components/board/FoldFailure";
import { HoldingCards } from "../../components/board/HoldingCards";
import { HoldingsTable } from "../../components/board/HoldingsTable";
import { AccountForm, AccountOutcome } from "../../components/board/AccountForm";
import { AccountList, ClosureOutcome } from "../../components/board/AccountList";
import { InstrumentForm, InstrumentOutcome } from "../../components/board/InstrumentForm";
import { TxnForm, TxnOutcome } from "../../components/board/TxnForm";
import { Kpis } from "../../components/board/Kpis";
import { SimulatedBanner } from "../../components/board/SimulatedBanner";
import { SegmentedControl, type Segment } from "../../components/primitives/SegmentedControl";
import { AppShell } from "../../components/shell/AppShell";
import { ChatRail } from "../../components/shell/ChatRail";
import { ScopeSwitcher } from "../../components/shell/ScopeSwitcher";
import { buttonClass } from "../../components/primitives/Button";
import { Panel } from "../../components/ui/Panel";
import { REFRESH_SECONDS, scopeName } from "../../lib/board";
import {
  DEFAULT_VIEW,
  FILTERS,
  applyView,
  filterHref,
  parseView,
  sortHref,
  viewHref,
} from "../../lib/holdings-view";
import { translator } from "../../lib/i18n";
import { currentLocale } from "../../lib/locale";
import { collapsedPanels } from "../../lib/panels-server";
import { parseVenue } from "../../lib/instrument-form";
import { readVenues } from "../../lib/server/instruments";
import { readInstruments } from "../../lib/server/ledger";
import { readPortfolio } from "../../lib/server/portfolio";
import { CLOSED_PARAM, CREATED_PARAM } from "../../lib/account-form";
import { readAccounts } from "../../lib/server/accounts";
import { addHref, addOpenKey, panelTitleKey, parseAddForm, parseKind } from "../../lib/txn-form";

/**
 * `/holdings` -- the full position list. `page-holdings.md`.
 *
 * "This is the page where the data-state system is most visible, and the only page that can
 * be built completely today." It reads the endpoint `/` already reads, so it needs no new
 * backend work; what it adds is the sort, the freshness filter, and the fact that the table
 * now has a page of its own rather than sitting under a portfolio summary.
 *
 * ## The table moved here, and `/` is not missing it
 *
 * `page-portfolio.md`'s layout is fixed and contains no holdings table: KPI row, coverage
 * banner, then charts. The table was on `/` because `/` was the only page. Two pages is also
 * what finally lets the nav rail carry links -- a chooser with one option lies about the
 * shape of what is behind it, which is why it carried none until now.
 *
 * ## Sort and filter are in the URL
 *
 * So a view is shareable, and so this page and its table ship no client JavaScript at all.
 * The decision, and why the spec's "client-side" line does not conflict with it, is in
 * `lib/holdings-view.ts`.
 *
 * ## What the footer is, and what it deliberately is not
 *
 * `page-holdings.md` asks the footer for cost basis, realised P&L and fees, with market
 * value and unrealised P&L reading `unavailable` when they are withheld. Those are the five
 * figures `Kpis` already renders, including the dashed-border treatment of the two that can
 * fail -- so this renders `Kpis` rather than a second implementation of the same five
 * states. It reports the **whole scope** and never the filtered subset: a total that
 * silently followed the filter would be a different number under the same label, and the
 * count beside the filter is what says how many rows are showing.
 *
 * `force-dynamic` because `next build` runs with no API reachable, and a page that tries to
 * prerender a fetch fails the Docker build instead of the request.
 */
export const dynamic = "force-dynamic";

const PATH = "/holdings";

export default async function Holdings({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);
  const collapsed = await collapsedPanels();
  const params = await searchParams;
  const { accounts, scope, result } = await readPortfolio(params.account);
  const view = parseView(params);

  // The catalogue is fetched only when the form is open. A second request on every
  // paint of this page would be paid by every reader who never opens it, and the read
  // is not scoped to the account so it cannot ride along on `readPortfolio` without
  // looking as though it were.
  const addForm = parseAddForm(params);
  const catalogue = addForm === "txn" ? await readInstruments() : null;
  const venueList = addForm === "instrument" ? await readVenues() : null;
  // A third read, on the same terms as the other two: only when its own panel is open.
  // Deliberately **not** the account list `readPortfolio` already carries -- that one is
  // the *active* accounts, because a switcher must not offer a scope nobody can add to,
  // and this panel has to show the closed ones or a mistaken closure has no way back.
  const accountPanel = addForm === "account" ? await readAccounts() : null;
  // What the last submission did, carried in the URL rather than in a flash cookie --
  // `acknowledgeAlert`'s rule: a cookie would have to be cleared, which is a second
  // write and a state that can be left behind. Passed through unvalidated, because
  // `outcomeKey` falls back to one sentence for anything it does not recognise.
  const wrote = typeof params.wrote === "string" ? params.wrote : null;

  // What the last create did, carried in the URL beside the transaction outcome. Three
  // parameters and not one, because they are three separately true things: what happened,
  // whether a history was scheduled, and whether the tick feed is waiting on a streamer
  // restart. `instrument-form.ts` owns which sentence each produces.
  const created = typeof params.created === "string" ? params.created : null;
  const enqueued = params.nohistory === undefined;
  const pendingFeed = params.pending !== undefined;

  // The account panel's two, and they are two parameters because they are two actions
  // with two closed outcome sets -- `already_exists` belongs to one and
  // `already_inactive` to the other, and one parameter would make the page guess which.
  const accountWrote = typeof params[CREATED_PARAM] === "string" ? params[CREATED_PARAM] : null;
  const accountClosed = typeof params[CLOSED_PARAM] === "string" ? params[CLOSED_PARAM] : null;

  const addPanel = (
    <Panel
      title={t(panelTitleKey(addForm))}
      meta={
        // `buttonClass` and not an underline, and `Button.tsx`'s own docstring records
        // this defect happening once already: bare text links in the top bar left the way
        // back from the expanded Ask panel "present and invisible". These three are the
        // only way to enter a transaction, add an instrument or open an account, and they
        // were three small underlined phrases in a panel header -- the entry point to
        // every write this product has, rendered as chrome. Reported by a reader who
        // could not find them.
        addForm === null ? (
          <div className="flex flex-wrap gap-2">
            <Link className={buttonClass("primary")} href={addHref(PATH, scope, "txn")}>
              {t(addOpenKey("txn"))}
            </Link>
            <Link className={buttonClass()} href={addHref(PATH, scope, "instrument")}>
              {t(addOpenKey("instrument"))}
            </Link>
            <Link className={buttonClass()} href={addHref(PATH, scope, "account")}>
              {t(addOpenKey("account"))}
            </Link>
          </div>
        ) : (
          <Link className={buttonClass()} href={addHref(PATH, scope, null)}>
            {t("txn.add.close")}
          </Link>
        )
      }
    >
      <div className="flex flex-col gap-3">
        {wrote === null ? null : <TxnOutcome outcome={wrote} t={t} />}
        {accountWrote === null ? null : <AccountOutcome outcome={accountWrote} t={t} />}
        {accountClosed === null ? null : <ClosureOutcome outcome={accountClosed} t={t} />}
        {created === null ? null : (
          <InstrumentOutcome
            outcome={created}
            enqueued={enqueued}
            liveAfterRestart={pendingFeed}
            t={t}
          />
        )}
        {addForm === null ? <p className="text-sm text-fg-muted">{t("txn.add.blurb")}</p> : null}
        {addForm === "txn" ? (
          catalogue === null || !catalogue.ok ? (
            // The form is refused rather than drawn empty. A selector with nothing in it
            // is a control whose activation cannot succeed, and this page has already
            // refused two of those.
            <p className="text-sm text-fg-muted">{t("txn.add.catalogue_unreachable")}</p>
          ) : (
            <TxnForm
              catalogue={catalogue.data}
              accounts={accounts}
              kind={parseKind(params, catalogue.data.kinds) ?? ""}
              scope={scope}
              t={t}
            />
          )
        ) : null}
        {addForm === "account" ? (
          accountPanel === null || !accountPanel.ok ? (
            // Refused rather than drawn empty, the rule the other two panels follow: a
            // `kind` selector with nothing in it is a control whose activation cannot
            // succeed. The list is unavailable for the same reason, and both halves of
            // this panel come from the one read.
            <p className="text-sm text-fg-muted">{t("account.add.unreachable")}</p>
          ) : (
            <div className="flex flex-col gap-4">
              <AccountForm panel={accountPanel.data} scope={scope} t={t} />
              {/* The list under the form, not beside it. The form is what a reader came
                  for and the list is what they check afterwards -- and it is the only
                  place a closed account is visible at all. */}
              <AccountList accounts={accountPanel.data.accounts} scope={scope} t={t} />
            </div>
          )
        ) : null}
        {addForm === "instrument" ? (
          venueList === null || !venueList.ok || venueList.data.venues.length === 0 ? (
            <p className="text-sm text-fg-muted">{t("instrument.add.venues_unreachable")}</p>
          ) : (
            <InstrumentForm
              venues={venueList.data.venues}
              // Non-null by construction: `parseVenue` answers null only for an empty
              // list, which the branch above has already refused.
              venue={parseVenue(params, venueList.data.venues) ?? venueList.data.venues[0]}
              scope={scope}
              t={t}
            />
          )
        ) : null}
      </div>
    </Panel>
  );

  const switcher = <ScopeSwitcher accounts={accounts} current={scope} t={t} basePath={PATH} />;
  const shell = (content: React.ReactNode) => (
    <AppShell
      accounts={accounts}
      scope={scope}
      active="holdings"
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

  if (!result.ok) {
    if (result.status === 422) {
      return shell(<FoldFailure detail={result.detail} switcher={switcher} t={t} />);
    }
    // An API that answered and declined is not an unreachable API, and telling somebody to
    // check a container instead of reading the sentence underneath sends them the wrong way.
    return shell(
      <Panel title={t("holdings.title")} meta={switcher}>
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
    // The form is offered here as well, and this is the branch where it matters most:
    // an empty scope is exactly when somebody needs to enter a transaction, and until
    // Unit 39 the honest answer was a seed script.
    return shell(
      <div className="space-y-4">
        <Panel title={t("holdings.title")} meta={switcher}>
          {/* An account with nothing in it is not an empty ledger, and sending somebody to the
              seed script would be wrong -- their other accounts have holdings. */}
          <p className="text-sm text-fg">
            {t(scope === null ? "board.empty.title" : "board.empty.scope.title")}
          </p>
          <p className="mt-1 text-sm text-fg-muted">
            {t(scope === null ? "board.empty.body" : "board.empty.scope.body")}
          </p>
        </Panel>
        {addPanel}
      </div>
    );
  }

  const rows = applyView(portfolio.positions, view);
  const segments: readonly Segment[] = FILTERS.map((filter) => ({
    value: filter,
    labelKey: `holdings.filter.${filter}`,
  }));

  return shell(
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {/* The rail carries the switcher on wide screens; this one is what a narrow viewport
            has, since the rail is hidden below 1024. Not a duplicate control -- the same
            links, rendered where they are reachable. */}
        <div className="lg:hidden">{switcher}</div>
        <AsOfEnvelope portfolio={portfolio} t={t} />
      </div>

      <CoverageBanner portfolio={portfolio} t={t} />
      <SimulatedBanner portfolio={portfolio} t={t} />

      {addPanel}

      <Panel
        title={scopeName(scope, accounts) ?? t("holdings.title")}
        meta={
          <div className="flex flex-wrap items-center justify-end gap-2">
            {/* The count is beside the filter rather than under the table, because the
                filter is what makes it differ from the position count: "8 of 10" is only
                honest if it sits next to the control that removed the other two. */}
            <span>
              {rows.length === portfolio.positions.length
                ? t("board.holdings.count", { count: portfolio.positions.length })
                : t("holdings.count.filtered", {
                    shown: rows.length,
                    total: portfolio.positions.length,
                  })}
            </span>
            <SegmentedControl
              segments={segments}
              value={view.filter}
              hrefFor={(value) => filterHref(PATH, scope, view, value as (typeof FILTERS)[number])}
              t={t}
              label={t("holdings.filter.label")}
            />
          </div>
        }
      >
        {rows.length === 0 ? (
          // A filter that matches nothing is not an empty portfolio, and the two must not
          // read alike: this one names the filter and offers the way back, because a reader
          // who arrived on a shared link may not know one is applied.
          <p className="text-sm text-fg-muted">
            {t("holdings.filter.empty")}{" "}
            <Link
              className="underline hover:text-fg"
              href={viewHref(PATH, scope, { ...view, filter: DEFAULT_VIEW.filter })}
            >
              {t("holdings.filter.clear")}
            </Link>
          </p>
        ) : (
          <>
            {/* Cards below 768 and the table above it, per FRONTEND_BRIEF.md section 7. A
                viewport query rather than the container query the table's own columns use,
                and the difference is deliberate: how many columns fit is a question about
                the space the table has, while table-versus-cards is a question about the
                device -- the brief puts the second at 768 along with the single column.

                Both are in the markup and one is hidden. At ten rows that is cheaper than
                shipping JavaScript to measure the viewport and flashing the wrong layout
                first; the row count at which it stops being cheaper is the reason this note
                is here rather than deleted. */}
            <div className="md:hidden">
              <HoldingCards portfolio={portfolio} rows={rows} scope={scope} t={t} />
            </div>
            <div className="hidden md:block">
              <HoldingsTable
                portfolio={portfolio}
                rows={rows}
                view={view}
                scope={scope}
                hrefFor={(column) => sortHref(PATH, scope, view, column)}
                t={t}
              />
            </div>
          </>
        )}
      </Panel>

      {/* The five figures are the scope's, not the filter's, and under a filtered table
          that has to be said rather than inferred: a reader seeing six rows above a market
          value covering ten would otherwise read one label as describing the other. Only
          shown when a filter is on, because an unfiltered page has nothing to disclaim. */}
      <Panel
        title={t("holdings.totals")}
        meta={
          view.filter === DEFAULT_VIEW.filter
            ? undefined
            : t("holdings.totals.unfiltered", { total: portfolio.positions.length })
        }
      >
        <Kpis portfolio={portfolio} t={t} />
      </Panel>
    </div>
  );
}
