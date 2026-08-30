import {
  type AlertDetail,
  type AlertRow,
  canAcknowledge,
  capabilityLabelKey,
  firedTodayLabel,
  listHref,
  referenceKey,
  ruleTypeKey,
  subjectKey,
} from "../../lib/alerts-view";
import { timestampUtc } from "../../lib/board";
import type { Messages, Translate } from "../../lib/i18n";
import { buttonClass } from "../primitives/Button";
import { AckForm } from "./AckForm";
import { RetireButton } from "./RuleForm";
import { StateChip } from "./StateChip";
import { TraceId } from "./TraceId";

/**
 * One alert's settings, its current reason, and its transition history.
 *
 * ## The back control exists at every width, and that is not decoration
 *
 * Below 1024 this panel fills the column and the list is hidden, so without it a reader who
 * selected a row has no way back. Twice in this project a control that existed and could not
 * be seen surfaced as the report *there is no button to go back*; here it would genuinely not
 * exist, which is worse. It carries the scope through `listHref`, because returning to a
 * different account's list would silently change what the figures are about.
 *
 * At 1024 and above the list is beside this panel and the control is redundant. It renders
 * anyway rather than being hidden at that width: a control whose presence depends on the
 * viewport is a control a reader cannot learn.
 *
 * ## The reason is dated
 *
 * `last_reason` **freezes**. Once a pair is in `INSUFFICIENT_DATA`, `decide` returns no
 * transition for any later reading, so no `alert_event` is written and the sentence stays at
 * the cause of entry -- and if a cold Redis recovers only for the reference bar to age out,
 * the newer cause is nowhere on the wire. So it is presented as of `last_reason_at` rather
 * than as current. Criterion 6 is satisfiable and the sentence is still not a live diagnosis.
 */
export function AlertDetailPanel({
  detail,
  accountId,
  t,
  trace,
}: {
  detail: AlertDetail;
  accountId: number | null;
  t: Translate;
  /** The three strings `TraceId` reads. It is a client island; `t` cannot cross. */
  trace: Messages;
}) {
  const back = (
    <a href={listHref(accountId)} className={buttonClass("secondary")}>
      {t("alerts.detail.back")}
    </a>
  );

  if (!detail.available || detail.alert === null) {
    return (
      <section className="space-y-3">
        {back}
        {/* A 200 with a token, not a 404 with a sentence. The page has to tell "no rule by
            that name" from "that rule is not evaluated on that instrument", and a token is
            what lets the copy be translated -- `unavailable_reason` is backend prose and
            therefore English, so it lives in a `title`. */}
        <p className="text-sm text-fg-muted" title={detail.unavailable_reason ?? undefined}>
          {t(unavailableKey(detail.unavailable_kind))}
        </p>
      </section>
    );
  }

  const row = detail.alert;
  const subject = subjectKey(row);
  const capability = capabilityLabelKey(row);
  const fired = firedTodayLabel(row);

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {back}
        {/* Criterion 8: `secondary`, because acking is routine, and there is no `primary`
            control anywhere on this page. Rendered only when the domain would accept it --
            `canAcknowledge` agrees with `domain/alert_engine.acknowledge`, including on the
            blind-but-was-firing case the seeded rule spends most of its life in. */}
        {canAcknowledge(row) ? <AckForm row={row} accountId={accountId} t={t} /> : null}
        {/* Retiring is about the rule and acknowledging is about this alert, which is
            why the control sits here and not on a row: a rule fanned out over four
            instruments has four rows and one rule, and a per-row control would ask
            which of the four it retires. */}
        <RetireButton rule={row.rule_key} scope={accountId} t={t} />
      </div>

      <header className="space-y-2">
        <h2 className="text-base font-medium">
          {t("alerts.detail.heading", {
            rule: row.rule_key,
            subject: subject === null ? (row.symbol ?? "") : t(subject),
          })}
        </h2>
        <StateChip row={row} t={t} title={row.last_reason ?? undefined} />
        {capability === null ? null : <p className="label">{t(capability)}</p>}
      </header>

      <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
        <Fact label={t("alerts.col.rule")} value={t(ruleTypeKey(row))} />
        {referenceKey(row) === null ? null : (
          <Fact label={t("alerts.col.reference")} value={t(referenceKey(row) as string)} />
        )}
        {row.threshold === null ? null : (
          <Fact label={t("alerts.col.threshold")} value={row.threshold} mono />
        )}
        {row.hysteresis === null ? null : (
          <Fact label={t("alerts.detail.hysteresis")} value={row.hysteresis} mono />
        )}
        {row.sustain_seconds === null ? null : (
          <Fact
            label={t("alerts.detail.sustain")}
            value={t("alerts.detail.seconds", { n: row.sustain_seconds })}
          />
        )}
        {row.cooldown_minutes === null ? null : (
          <Fact
            label={t("alerts.detail.cooldown")}
            value={t("alerts.detail.minutes", { n: row.cooldown_minutes })}
          />
        )}
        {row.max_per_trading_day === null ? null : (
          <Fact label={t("alerts.detail.cap")} value={String(row.max_per_trading_day)} />
        )}
        <Fact label={t("alerts.detail.version")} value={String(row.rule_version)} />
        {/* Its own key rather than the count sentence with the digits stripped out: that
            worked in English by accident and would leave a Chinese label mid-phrase. */}
        <Fact
          label={t("alerts.detail.fired")}
          value={t(fired.key, fired.count === undefined ? undefined : { count: fired.count })}
        />
      </dl>

      <div>
        <h3 className="label">{t("alerts.detail.reason")}</h3>
        {row.last_reason === null ? (
          <p className="mt-1 text-sm text-fg-muted">{t("alerts.detail.reason_none")}</p>
        ) : (
          <p className="mt-1 text-sm">
            {row.last_reason}
            {row.last_reason_at === null ? null : (
              <span className="label ml-2">
                {t("alerts.detail.reason_at", { time: timestampUtc(row.last_reason_at) })}
              </span>
            )}
          </p>
        )}
      </div>

      <Timeline detail={detail} t={t} trace={trace} />
    </section>
  );
}

/**
 * The event timeline, and the block `page-alerts.md` calls most worth keeping full width.
 *
 * Newest first, which is how the endpoint orders it -- and the bound drops the oldest, which
 * is the half a reader is least likely to want. Each row carries its `trace_id`, because that
 * is "the single most useful thing on this page for a self-hosting user".
 */
function Timeline({
  detail,
  t,
  trace,
}: {
  detail: AlertDetail;
  t: Translate;
  trace: Messages;
}) {
  return (
    <div>
      <h3 className="label">{t("alerts.timeline.heading")}</h3>
      {detail.events.length === 0 ? (
        // A real answer for a rule that has never been evaluated, and distinct from the
        // refusal above -- which says the subject was not found rather than that it has no
        // history.
        <p className="mt-1 text-sm text-fg-muted">{t("alerts.timeline.empty")}</p>
      ) : (
        <ol className="mt-2 space-y-2">
          {detail.events.map((event, index) => (
            <li
              key={`${event.occurred_at}|${index}`}
              className="border-l border-border pl-3 text-sm"
            >
              <p className="flex flex-wrap items-baseline gap-x-2">
                <span>
                  {t("alerts.timeline.transition", {
                    from_state: event.from_state,
                    to_state: event.to_state,
                  })}
                </span>
                <span className="label mono">{timestampUtc(event.occurred_at)}</span>
              </p>
              {event.reason === null ? null : (
                <p className="text-xs text-fg-muted">{event.reason}</p>
              )}
              <p className="mt-1">
                <TraceId traceId={event.trace_id} messages={trace} />
              </p>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

/**
 * Which sentence a refused subject gets. Per-page copy over shared tokens.
 *
 * `services/alerts.ALERT_UNAVAILABLE_KINDS` is the closed set and this is the alerts page's
 * wording for it -- the same asymmetry `pnl-view.unavailableKey` and
 * `holding-view.holdingUnavailableKey` already have, because a sentence about "that rule" is
 * wrong on a page whose subject is a rule.
 *
 * It falls back rather than rendering the token, so a new backend kind ships as a vague
 * sentence somebody wrote instead of as `not_paired_with_symbol` on the page.
 */
const UNAVAILABLE_KEYS: Record<string, string> = {
  unknown_rule: "alerts.detail.unavailable.unknown_rule",
  not_paired_with_symbol: "alerts.detail.unavailable.not_paired_with_symbol",
};

function unavailableKey(kind: string | null): string {
  if (kind === null) return "alerts.detail.unavailable.unknown";
  return UNAVAILABLE_KEYS[kind] ?? "alerts.detail.unavailable.unknown";
}

function Fact({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className={`text-sm ${mono ? "mono" : ""}`}>{value}</dd>
    </div>
  );
}

export type { AlertRow };
