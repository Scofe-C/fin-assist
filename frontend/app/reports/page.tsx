import Link from "next/link";

import { AppShell } from "../../components/shell/AppShell";
import { ChatRail } from "../../components/shell/ChatRail";
import { ScopeSwitcher } from "../../components/shell/ScopeSwitcher";
import { Panel } from "../../components/ui/Panel";
import { StatusToken } from "../../components/primitives/StatusToken";
import { scopeFromParam, dateOnlyUtc } from "../../lib/board";
import type { Account } from "../../lib/board";
import { translator } from "../../lib/i18n";
import { currentLocale } from "../../lib/locale";
import { fmtMoney, fmtPct } from "../../lib/money";
import { collapsedPanels } from "../../lib/panels-server";
import { figureState, proseState, reportHref } from "../../lib/reports-view";
import type { Figure } from "../../lib/reports-view";
import { fetchJson } from "../../lib/server/api";
import { readReports } from "../../lib/server/reports";

/**
 * `/reports` -- the archive. `page-reports.md`, as corrected in Unit 29a.
 *
 * ## It is a list of documents, not a period explorer
 *
 * The original spec asked for a `1M 3M YTD 1Y Since-hold Custom` selector over live
 * figures. The table settles it rather than taste: `report` carries
 * `CHECK (period_kind IN ('weekly','monthly'))` and
 * `UNIQUE (user_id, period_kind, period_start)`, so `3M`, `YTD` and `Custom` have no
 * representation at all. What that spec wanted from a `1M` selector already exists
 * on `/` as the P&L range, computed live; this page is what a frozen document is
 * for -- a thing that says the same numbers next year as it does today.
 *
 * ## Zero client JavaScript
 *
 * Like `/` and `/holdings` and unlike `/alerts`, which needs a countdown. Nothing
 * here is live: a report is frozen by definition, so there is no figure whose
 * staleness a reader could be misled by.
 *
 * ## `?account=` is carried and does not filter
 *
 * The same as `/alerts`, and for a related reason: `agent_report` writes one report
 * per user over every account, because `build_facts` is called with `account_id`
 * left at `None`. Filtering here would invent a dimension the stored document does
 * not have. The scope still travels so that moving between pages keeps it.
 *
 * `force-dynamic` because `next build` runs with no API reachable.
 */
export const dynamic = "force-dynamic";

const KINDS = [
  { key: "all", value: undefined },
  { key: "monthly", value: "monthly" },
  { key: "weekly", value: "weekly" },
] as const;

export default async function Reports({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);
  const collapsed = await collapsedPanels();
  const params = await searchParams;

  const accountsResult = await fetchJson<Account[]>("/v1/accounts");
  const accounts = accountsResult.ok ? accountsResult.data : [];
  const scope = scopeFromParam(params.account, accounts);

  const kindParam = typeof params.kind === "string" ? params.kind : undefined;
  // Only a value the archive can have reaches the API. An unknown one is answered
  // 422 by the endpoint on purpose -- "you have no quarterly reports" is a wrong
  // answer to a typo -- and a page that forwarded it would render that 422 as an
  // unreachable API, which is a third wrong answer.
  const kind = KINDS.some((k) => k.value === kindParam) ? kindParam : undefined;
  const listResult = await readReports(kind);

  const switcher = <ScopeSwitcher accounts={accounts} current={scope} t={t} basePath="/reports" />;
  const shell = (content: React.ReactNode) => (
    <AppShell
      accounts={accounts}
      scope={scope}
      active="reports"
      collapsed={collapsed}
      chat={<ChatRail scope={scope} accounts={accounts} locale={locale} />}
      t={t}
    >
      {content}
    </AppShell>
  );

  if (!listResult.ok) {
    // An API that answered and declined is not an unreachable API, and here the
    // difference is the whole message: "you have no reports yet" is an ordinary,
    // reassuring answer on this page, so a failure rendered as an empty archive
    // would be indistinguishable from the truth.
    return shell(
      <Panel title={t("reports.title")} meta={switcher}>
        <p className="text-fg text-sm">{t("reports.unreachable")}</p>
        <p className="mono text-fg-subtle mt-1 text-xs">
          {listResult.status === 0
            ? listResult.detail
            : `${listResult.status} ${listResult.detail}`}
        </p>
      </Panel>
    );
  }

  const { reports, base_currency: currency } = listResult.data;

  const filters = (
    <div className="flex gap-2">
      {KINDS.map((option) => {
        const href = option.value
          ? `/reports?kind=${option.value}`
          : "/reports";
        const active = option.value === kind;
        return (
          <Link
            key={option.key}
            href={href}
            aria-current={active ? "true" : undefined}
            className={`label ${active ? "text-fg" : "text-fg-muted"}`}
          >
            {t(`reports.kind.${option.key}`)}
          </Link>
        );
      })}
    </div>
  );

  if (reports.length === 0) {
    return shell(
      <Panel title={t("reports.title")} meta={switcher}>
        <p className="text-fg text-sm">{t("reports.empty.title")}</p>
        <p className="text-fg-muted mt-1 text-sm">{t("reports.empty.body")}</p>
      </Panel>
    );
  }

  return shell(
    <div className="space-y-3">
      <Panel title={t("reports.title")} meta={switcher}>
        <p className="text-fg-muted text-sm">{t("reports.subtitle")}</p>
        {/* The filters sit with the table, not with the title: they change what the
            table below shows, and putting them in the header rule of a panel whose
            body is one sentence made the page read as two panels named the same
            thing -- which is what it looked like when it was first rendered. */}
        <div className="mt-2">{filters}</div>
      </Panel>

      {/* Titled by the filter in force rather than by the resource, so the panel
          says what the table below is showing. "Reports" twice on one page and
          "Period" above a Period column were both what it read as first. */}
      <Panel
        title={t(`reports.kind.${kind ?? "all"}`)}
        meta={<span className="label">{reports.length}</span>}
      >
        <table className="w-full text-sm">
          <thead>
            <tr className="label text-left">
              <th scope="col">{t("reports.list.period")}</th>
              <th scope="col" className="text-right">
                {t("reports.list.coverage")}
              </th>
              <th scope="col" className="text-right">
                {t("reports.list.twr")}
              </th>
              <th scope="col" className="text-right">
                {t("reports.list.pnl")}
              </th>
              <th scope="col" className="text-right">
                {t("reports.list.prose")}
              </th>
            </tr>
          </thead>
          <tbody>
            {reports.map((row) => {
              const coverage = figureState(row.coverage as Figure);
              const twr = figureState(row.twr as Figure);
              const total = figureState(row.pnl_total as Figure);
              return (
                // `relative` is the containing block `.row-link::after` stretches
                // against, and the class belongs on the **anchor**. Both halves,
                // because this row had neither: the class sat on the `<tr>`, whose
                // `::after` is not a link and had no positioned ancestor either, so
                // eight invisible viewport-sized boxes covered the page and every
                // click on it did nothing. `HoldingsTable` is the pairing to copy.
                <tr key={row.id} className="relative">
                  <th scope="row" className="text-left font-normal">
                    {/* One anchor per row, and the whole row is the target through
                        `.row-link::after` in globals.css. The destination exists --
                        a link into an unbuilt route cannot be told from a broken
                        one, which is why this page and its detail landed together.

                        `prefetch: false` since Unit 30d-2, for `NavRail`'s reason on
                        `/settings` rather than for bandwidth: rendering a report
                        **writes** -- `seen_at` on any proposal card it draws, which
                        starts the thirty-day clock that expires it. A prefetch on
                        hover would spend the reader's one first viewing on a report
                        they never opened, and the card would then expire on schedule
                        for a page nobody read. Next's prefetch does not run this page
                        on today's build; that is a measurement rather than a property
                        of the design, and this prop is what makes it a guarantee. */}
                    <Link
                      className="row-link"
                      href={reportHref(row.id, scope)}
                      prefetch={false}
                    >
                      {t(`reports.kind.${row.period_kind}`)} {dateOnlyUtc(row.period_start)}
                    </Link>
                  </th>
                  <td className="num text-right">
                    {coverage.kind === "value" ? (
                      fmtPct(coverage.value)
                    ) : (
                      <StatusToken kind="unavailable" t={t} />
                    )}
                  </td>
                  <td className="num text-right">
                    {twr.kind === "value" ? (
                      fmtPct(twr.value)
                    ) : (
                      <StatusToken kind="unavailable" t={t} />
                    )}
                  </td>
                  <td className="num text-right">
                    {total.kind === "value" ? (
                      fmtMoney(total.value, currency)
                    ) : (
                      <StatusToken kind="unavailable" t={t} />
                    )}
                  </td>
                  {/* Structure and ink weight, never hue: prose state is not a
                      direction of money, and the one rule this design has about
                      colour would stop meaning anything if it were. */}
                  <td className="label text-right">
                    {t(`reports.prose.${proseState(row)}`)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
