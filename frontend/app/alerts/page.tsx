import { AutoRefresh } from "../../components/shell/AutoRefresh";
import Link from "next/link";
import { AlertDetailPanel } from "../../components/alerts/AlertDetailPanel";
import { AlertList } from "../../components/alerts/AlertList";
import { RuleForm, RuleOutcome } from "../../components/alerts/RuleForm";
import { AppShell } from "../../components/shell/AppShell";
import { ChatRail } from "../../components/shell/ChatRail";
import { ScopeSwitcher } from "../../components/shell/ScopeSwitcher";
import { Panel } from "../../components/ui/Panel";
import {
  CREATABLE_RULE_TYPES,
  LIVE_DURATION_KEYS,
  TRACE_KEYS,
  ackOutcomeKey,
  actionableCount,
  drawdownDefault,
  fansOutOverInstruments,
  parseSelection,
} from "../../lib/alerts-view";
import { REFRESH_SECONDS, scopeFromParam, timestampUtc } from "../../lib/board";
import type { Account } from "../../lib/board";
import { pick, translator } from "../../lib/i18n";
import { currentLocale } from "../../lib/locale";
import { collapsedPanels } from "../../lib/panels-server";
import { fetchJson } from "../../lib/server/api";
import { readAlertDetail, readAlerts } from "../../lib/server/alerts";
import { readPreferences } from "../../lib/server/preferences";

/**
 * `/alerts` -- what the state machine is doing, and the one way a person answers it.
 * `page-alerts.md`.
 *
 * ## One route, and the selection is a query parameter
 *
 * The spec asks for a docked detail panel at 1024 and above and "the detail becomes a route"
 * below it. Both are satisfied by `?rule=&symbol=`: the detail is already a distinct URL at
 * every width, so it is shareable for the reason the holdings sort is, and there is one
 * render rather than two routes with two copies of the same panel.
 *
 * What the width decides is which column is **visible**. Above 1024 both render side by side.
 * Below it, a selection hides the list and the detail fills the column -- and with no
 * selection the list renders rather than an empty panel. The back control inside the panel is
 * what makes the narrow case survivable; it is not optional there, because the list is gone.
 *
 * ## Why this page has one client component and the other two have none
 *
 * `/` and `/holdings` ship zero client JavaScript, which is a stated property. This page
 * cannot: the sustain countdown and criterion 4's elapsed queued count are both live figures,
 * and a countdown frozen at 43 seconds reads as a stalled machine rather than a stale page.
 * `components/alerts/LiveDuration.tsx` is the whole of it, it is progressive, and every
 * decision it would otherwise make is a pure function in `lib/alerts-view.ts`.
 *
 * ## `?account=` is carried but does not filter
 *
 * Deliberately, and it is worth saying rather than leaving to be discovered. The scope
 * travels through every link so that moving between pages keeps it, and it changes nothing
 * on this one.
 *
 * This paragraph used to say alert rules belong to a user and not to an account, and that
 * the open question about it was what blocked rule creation. Migration 029 answered it:
 * `alert_rule.spec` carries an `account_id`, required for every instrument-scoped type and
 * forbidden for `metric_threshold`. So the form exists now. Filtering the *list* by the
 * scope is still not done -- a portfolio rule is about no account and would have to either
 * vanish or always show, and neither reads right -- so the two questions came apart rather
 * than one answering the other.
 *
 * `force-dynamic` because `next build` runs with no API reachable.
 */
export const dynamic = "force-dynamic";

export default async function Alerts({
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
  // `params.scope` is the third argument and not a fourth shape of the same thing:
  // it says which *kind* of alert `?rule=` addresses, where `params.account` says
  // which account the figures are about. Two different words called scope, and the
  // page reads both -- so this is the one place worth naming the difference.
  const selection = parseSelection(params.rule, params.symbol, params.scope);

  // Issued together. The list does not depend on the detail's answer and both are needed for
  // one paint above 1024, so sequencing them would double the latency -- and it keeps the
  // failure modes independent, which matters because a detail read that refuses with
  // `unknown_rule` must not take the list down with it.
  const [listResult, detailResult, prefsResult] = await Promise.all([
    readAlerts(),
    selection === null ? Promise.resolve(null) : readAlertDetail(selection),
    // Third in the same batch, and its failure is not this page's failure: the rule
    // form works with an empty threshold field, which is exactly what an unset
    // preference produces anyway. `markSeen`'s degradation argument one page over --
    // the cautious direction is the one that claims less.
    readPreferences(),
  ]);
  const riskPreference = prefsResult.ok
    ? (prefsResult.data.preferences.find((entry) => entry.key === "risk_tolerance") ?? null)
    : null;

  const switcher = <ScopeSwitcher accounts={accounts} current={scope} t={t} basePath="/alerts" />;
  const shell = (content: React.ReactNode) => (
    <AppShell
      accounts={accounts}
      scope={scope}
      active="alerts"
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

  if (!listResult.ok) {
    // An API that answered and declined is not an unreachable API. On this page in
    // particular the distinction is load-bearing: an empty alert list is the reassuring
    // answer to "is anything wrong", so a failure that rendered as one would be the worst
    // available outcome.
    return shell(
      <Panel title={t("alerts.title")} meta={switcher}>
        <p className="text-sm text-fg">{t("alerts.failed.title")}</p>
        <p className="mt-1 text-sm text-fg-muted">
          {t(listResult.status === 0 ? "alerts.failed.unreachable" : "common.api_error")}
        </p>
        <p className="mono mt-1 text-xs text-fg-subtle">
          {listResult.status === 0
            ? listResult.detail
            : `${listResult.status} ${listResult.detail}`}
        </p>
      </Panel>
    );
  }

  const alerts = listResult.data;
  const outcome = typeof params.ack === "string" ? params.ack : null;
  const ruleOutcome = typeof params.rule_outcome === "string" ? params.rule_outcome : null;
  const adding = params.add === "rule";
  // The default is the type most rules are. An unknown value falls back rather than
  // rendering a form with no fields, which is what a hand-edited URL would otherwise do.
  const ruleType =
    typeof params.rule_type === "string" &&
    (CREATABLE_RULE_TYPES as readonly string[]).includes(params.rule_type)
      ? params.rule_type
      : "drawdown_from_ref";
  // Computed once for both places the form is rendered, so the two cannot disagree
  // about a field's starting value.
  const riskDefault = drawdownDefault(riskPreference, fansOutOverInstruments(ruleType));

  // `available: false` means this user has no rules at all, which is not the same as every
  // rule being quiet -- and an empty list is what reads as calm. The empty state names the
  // space rather than pretending to be a list of nothing.
  if (!alerts.available || alerts.alerts.length === 0) {
    // The create panel belongs here as much as below, and more: a reader with no rules is
    // the one who most needs to write one. Returning early without it made the empty state
    // a dead end -- the page's only way forward not existing, which is the same refusal
    // this codebase makes about a row that links nowhere, pointing the other way.
    return shell(
      <div className="space-y-4">
        <RuleOutcome outcome={ruleOutcome} t={t} />
        <Panel title={t("alerts.title")} meta={switcher}>
          <p className="text-sm text-fg">{t("alerts.empty.title")}</p>
          <p className="mt-1 text-sm text-fg-muted">{t("alerts.empty.body")}</p>
          {adding ? null : (
            <p className="mt-3">
              <AddRuleLink scope={scope} label={t("alerts.rule.add")} />
            </p>
          )}
        </Panel>
        {adding ? (
          <Panel title={t("alerts.rule.legend")}>
            <RuleForm
              accounts={accounts}
              ruleType={ruleType}
              scope={scope}
              riskDefault={riskDefault}
              t={t}
            />
          </Panel>
        ) : null}
      </div>
    );
  }

  const needing = actionableCount(alerts.alerts);
  const detail = detailResult !== null && detailResult.ok ? detailResult.data : null;
  // Picked here and threaded down, because the three client islands cannot receive `t`: a
  // translator is a function, and a function does not cross the server boundary. Each island
  // exports the keys it reads, so the props say which copy it uses rather than handing over
  // all 291 strings and hoping.
  const live = pick(locale, LIVE_DURATION_KEYS);
  const trace = pick(locale, TRACE_KEYS);

  return shell(
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {/* The rail carries the switcher above 1024; this one is what a narrow viewport has.
            The same links, rendered where they are reachable. */}
        <div className="lg:hidden">{switcher}</div>
        <span className="label">
          {alerts.as_of === null ? null : t("board.as_of", { at: timestampUtc(alerts.as_of) })}
        </span>
      </div>

      {/* The outcome of the last acknowledgement, carried in the URL by the server action.
          Three of the four outcomes are not "done" -- already acknowledged, not firing, and a
          rule that no longer exists -- so a redirect that said nothing would leave a reader
          pressing a button that appears to do nothing. `role="status"` so it is announced. */}
      {outcome === null ? null : (
        <p role="status" className="rounded-control border border-border bg-surface p-2 text-sm">
          {t(ackOutcomeKey(outcome))}
        </p>
      )}

      {/* The create panel and its outcome. Open on `?add=rule`, which is where a refusal
          sends the reader back to -- a refusal that also closed the panel would mean
          retyping the whole rule to fix one field. */}
      <RuleOutcome outcome={ruleOutcome} t={t} />
      {adding ? (
        <Panel title={t("alerts.rule.legend")}>
          <RuleForm
              accounts={accounts}
              ruleType={ruleType}
              scope={scope}
              riskDefault={riskDefault}
              t={t}
            />
        </Panel>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_380px]">
        {/* Below 1024 a selection hides the list, because the detail fills the column there
            and two stacked panels would bury the panel the reader just asked for. Above it
            both are visible. The list is never hidden when nothing is selected. */}
        <div className={selection === null ? "" : "hidden lg:block"}>
          <Panel
            title={t("alerts.title")}
            meta={
              <span className="flex items-center gap-3">
                {adding ? null : (
                  <AddRuleLink scope={scope} label={t("alerts.rule.add")} />
                )}
                {needing === 0
                  ? t("alerts.count.none")
                  : t("alerts.count.actionable", { n: needing })}
              </span>
            }
          >
            <p className="mb-3 text-sm text-fg-muted">{t("alerts.lead")}</p>
            <AlertList
              alerts={alerts.alerts}
              selection={selection}
              accountId={scope}
              t={t}
              live={live}
            />
          </Panel>
        </div>

        <div className={selection === null ? "hidden lg:block" : ""}>
          <Panel title={t("alerts.timeline.heading")}>
            {detail === null ? (
              // Nothing selected above 1024, or the detail read failed. Both are a hint
              // rather than an error: the list beside this panel is intact, and a reader who
              // has not chosen a row has not met a problem.
              <p className="text-sm text-fg-muted">{t("alerts.detail.hint")}</p>
            ) : (
              <AlertDetailPanel detail={detail} accountId={scope} t={t} trace={trace} />
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}


/**
 * The way into the create panel.
 *
 * A `<Link>` and not a button: opening a form changes nothing, so it is navigation, and
 * writing it as a control would be the third thing on this page that looks pressable and
 * is not. `?add=rule` is the same parameter `addTransaction` uses on `/holdings`, so a
 * refusal can send the reader straight back to an open panel.
 */
function AddRuleLink({ scope, label }: { scope: number | null; label: string }) {
  const query = new URLSearchParams();
  if (scope !== null) query.set("account", String(scope));
  query.set("add", "rule");
  return (
    <Link
      href={`/alerts?${query.toString()}`}
      className={
        "inline-flex h-8 items-center rounded-control border border-control-edge px-3 " +
        "text-sm text-fg-muted hover:border-fg-muted hover:text-fg " +
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive"
      }
    >
      {label}
    </Link>
  );
}
