import {
  accountLabel,
  type AlertRow,
  alertHref,
  capabilityLabelKey,
  firedTodayLabel,
  isSelected,
  notificationKey,
  referenceKey,
  ruleTypeKey,
  saysNoFurtherEvaluation,
  type Selection,
  sortedAlerts,
  subjectKey,
} from "../../lib/alerts-view";
import { timestampUtc } from "../../lib/board";
import type { Messages, Translate } from "../../lib/i18n";
import { QueuedFor, SustainCountdown } from "./LiveDuration";
import { StateChip } from "./StateChip";

/**
 * The rule list. Cards rather than a table, and that is a data decision.
 *
 * `page-alerts.md` names six fields for a row -- instrument, rule type, reference, threshold,
 * state chip, last transition -- and then requires four things that do not fit a cell: the
 * `INSUFFICIENT_DATA` snapshot, a live countdown, the `notification queued` window, and the
 * resolved-rule sentence. Unit 14 measured what happens when a table's declared widths
 * exceed its container, and this page's own detail panel takes 380px of the same container,
 * so a seven-column table here would land in exactly that arithmetic with no room to shed.
 *
 * The list is also **not** the holdings table's problem in miniature: there are no money
 * columns to align, so nothing is lost by giving each row two lines of its own.
 */
export function AlertList({
  alerts,
  selection,
  accountId,
  t,
  live,
}: {
  alerts: AlertRow[];
  selection: Selection;
  accountId: number | null;
  t: Translate;
  /**
   * The copy the two client islands read, picked by the page.
   *
   * Threaded rather than derived here, because this is a server component and the islands
   * are not: a `Translate` cannot cross that boundary, which is exactly the defect this page
   * shipped for one build. `LIVE_DURATION_KEYS` is the list.
   */
  live: Messages;
}) {
  // Attention first, always. `page-alerts.md` states it unconditionally, which is why it is
  // not a URL parameter like the holdings sort -- and why the comparator lives in
  // `lib/alerts-view.ts` where a test can reach it.
  const rows = sortedAlerts(alerts);

  return (
    <ul className="space-y-2">
      {rows.map((row) => (
        <li key={`${row.rule_key}|${row.symbol ?? ""}`}>
          <AlertCard
            row={row}
            selection={selection}
            accountId={accountId}
            t={t}
            live={live}
          />
        </li>
      ))}
    </ul>
  );
}

function AlertCard({
  row,
  selection,
  accountId,
  t,
  live,
}: {
  row: AlertRow;
  selection: Selection;
  accountId: number | null;
  t: Translate;
  live: Messages;
}) {
  const selected = isSelected(row, selection);
  // Every row is a link, portfolio-scoped ones included. The guard that used to sit here
  // said a portfolio row "has no address", which was true until the route landed:
  // `alertHref` carries `scope=portfolio`, `parseSelection` reads it and
  // `/v1/alerts/{rule}/portfolio` answers it. It is the same guard `AckForm` carried and
  // Unit 27 removed for the same reason -- a rule that can fire and cannot be opened is a
  // rule nobody can acknowledge.
  const href = alertHref(row, accountId);
  const subject = subjectKey(row);
  const account = accountLabel(row);
  const capability = capabilityLabelKey(row);
  const notification = notificationKey(row);
  const fired = firedTodayLabel(row);

  const body = (
    <div
      className={`rounded-control border p-3 ${
        selected ? "border-fg bg-surface-raised" : "border-border bg-surface"
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          {/* Criterion 10. A portfolio-scoped row has no symbol, and both obvious
              fallbacks are wrong: a blank cell reads as a lookup that failed, and the rule
              key in the symbol column reads as a symbol. So it gets its own token, and the
              decision is `subjectKey` rather than a `??` here. */}
          <span className="mono text-sm font-medium">
            {subject === null ? row.symbol : t(subject)}
          </span>
          {row.exchange === null ? null : <span className="label">{row.exchange}</span>}
        </span>
        <StateChip row={row} t={t} title={row.last_reason ?? undefined} />
      </div>

      {/* The reference is **not** an implementation detail -- the spec says so outright, and
          the reason is that a 5% drawdown from yesterday's close is not a 5% drawdown from
          today's open. A reader comparing two rules cannot know that unless the row says
          which. `referenceKey` returns null for a rule type that has no reference concept,
          which is a genuinely empty cell rather than a missing one. */}
      <p className="mt-1.5 text-xs text-fg-muted">
        <span>{t(ruleTypeKey(row))}</span>
        {referenceKey(row) === null ? null : (
          <>
            <span aria-hidden="true"> / </span>
            <span>{t(referenceKey(row) as string)}</span>
          </>
        )}
        {row.threshold === null ? null : (
          <>
            <span aria-hidden="true"> / </span>
            <span className="mono">{row.threshold}</span>
          </>
        )}
        {/* An instrument-scoped rule is about one account and the row has to say which:
            the same price gives two verdicts under two average costs, so a drawdown a
            reader cannot attribute to an account is a number they cannot check. Three
            answers, decided in `accountLabel` -- a portfolio rule prints nothing here
            because `subjectKey` has already said it spans everything. */}
        {account.kind === "none" ? null : (
          <>
            <span aria-hidden="true"> / </span>
            <span>
              {account.kind === "named" ? account.name : t(account.messageKey)}
            </span>
          </>
        )}
      </p>

      {/* One visual, three labels. Which of the three is the difference between waiting for
          a module, waiting for different work, and waiting for a trading calendar. */}
      {capability === null ? null : <p className="label mt-1">{t(capability)}</p>}

      {/* Criterion 5: the transition table gives RESOLVED exactly one exit and it is the
          trading day rolling over. Without saying so the row reads as stuck. */}
      {saysNoFurtherEvaluation(row) ? (
        <p className="label mt-1">{t("alerts.resolved.note")}</p>
      ) : null}

      <SustainCountdown row={row} messages={live} />

      {/* Criterion 4. The four outbox states get four sentences rather than a boolean,
          because `failed` and `abandoned` mean the mail will not arrive and that looks
          exactly like `pending` to anyone asking only "has it been sent". */}
      {notification === null ? null : (
        <p className="label mt-1">
          <span>{t(notification)}</span>
          <span aria-hidden="true"> </span>
          <QueuedFor row={row} messages={live} />
        </p>
      )}

      <p className="label mt-1.5 flex flex-wrap gap-x-3">
        {/* Zero fires and no count at all are different claims: `{row.fired_today}` renders
            nothing for null and "0" for zero, so the distinction survives by accident one
            way and is lost the other. */}
        <span>{t(fired.key, fired.count === undefined ? undefined : { count: fired.count })}</span>
        {row.state_updated_at === null ? null : (
          <span className="mono">{timestampUtc(row.state_updated_at)}</span>
        )}
      </p>
    </div>
  );

  return (
    <a href={href} className="block rounded-control focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive">
      {body}
    </a>
  );
}
