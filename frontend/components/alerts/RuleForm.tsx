import Link from "next/link";

import { createAlertRule, retireAlertRule } from "../../app/actions";
import { buttonClass } from "../primitives/Button";
import {
  CREATABLE_METRICS,
  CREATABLE_REFERENCES,
  CREATABLE_RULE_TYPES,
  RULE_COMPARATORS,
  fansOutOverInstruments,
  ruleOutcomeKey,
} from "../../lib/alerts-view";
import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";

/**
 * Creating and retiring an alert rule -- the input `/alerts` had none of.
 *
 * Until Unit 51 this page could show rules and acknowledge them and nothing else, and the
 * page's own docstring said why: `alert_rule` had no account, and whether it should was an
 * open question. Migration 029 answered it, so the blocker was gone and only the form was
 * missing.
 *
 * ## No client JavaScript, and the type selector is why that costs something
 *
 * Which fields a rule has depends on its type -- a drawdown is about an account and a
 * reference, a metric threshold about a metric and a comparator -- and a `<select>` that
 * changed the fields would need a listener. So the type is a row of `<Link>`s carrying
 * `?rule_type=`, exactly as `TxnForm`'s kind tabs are, and switching costs a round trip.
 * That is the honest trade on a page whose only island owns a clock: a second island to
 * save one navigation would be client JavaScript on a form somebody uses twice a month.
 *
 * `aria-current` rather than disabling the active tab, so a reader arriving by keyboard is
 * not trapped on a dead element.
 *
 * ## The form offers only what can be evaluated
 *
 * Two types of the four the schema admits, six metrics of the eight, three references of
 * the four. A rule outside those is refused by the backend with its own token, so this is
 * what a reader is *shown* rather than the only thing enforced -- but showing more would be
 * a control whose activation cannot succeed, which is the same refusal `TxnForm` makes for
 * an empty selector and the board makes for a row that links nowhere.
 *
 * ## The threshold is typed in the unit the page prints
 *
 * A drawdown is always a percentage and the label says so. A metric is a percentage for
 * four of the six and a bare ratio for `hhi` and `avg_pairwise_corr` -- an HHI of 0.19 is
 * the number people quote, and asking for it as a percentage is how somebody writes 19
 * and gets a rule that never fires.
 *
 * That distinction is a **sentence under the field** rather than a label that follows the
 * `<select>`, and the reason is the one above: without a listener the label cannot change
 * when the metric does. Making it change would mean either a second island or a round
 * trip per metric, and neither is worth it for a hint. `domain/alert_rules.METRIC_IS_PERCENT`
 * is what actually converts, and it is one table, so being vague here costs nothing.
 */
export function RuleForm({
  accounts,
  ruleType,
  scope,
  riskDefault,
  t,
}: {
  accounts: readonly Account[];
  ruleType: string;
  scope: number | null;
  /**
   * What the threshold field starts on, from the reader's own risk setting, or `null`.
   *
   * Decided by `alerts-view.drawdownDefault` and passed in rather than read here: the
   * rule about which tiers may be treated as the user's own is `domain/preferences`',
   * this is a third surface applying it, and a component cannot be tested.
   */
  riskDefault: string | null;
  t: Translate;
}) {
  const instrumentScoped = fansOutOverInstruments(ruleType);

  if (instrumentScoped && accounts.length === 0) {
    return <p className="text-sm text-fg-muted">{t("alerts.rule.outcome.account_required")}</p>;
  }

  return (
    <div className="flex flex-col gap-3">
      <nav className="flex flex-wrap gap-1.5" aria-label={t("alerts.rule.type")}>
        {CREATABLE_RULE_TYPES.map((offered) => (
          <Link
            key={offered}
            href={typeHref(scope, offered)}
            aria-current={offered === ruleType ? "page" : undefined}
            className={
              "inline-flex h-8 items-center rounded-control border px-3 text-sm " +
              "focus-visible:outline-2 focus-visible:outline-offset-2 " +
              "focus-visible:outline-fg-interactive " +
              (offered === ruleType
                ? "border-fg bg-fg text-page"
                : "border-control-edge text-fg-muted hover:border-fg-muted hover:text-fg")
            }
          >
            {t(`alerts.rule.type.${offered}`)}
          </Link>
        ))}
      </nav>

      <form action={createAlertRule} className="flex flex-col gap-3">
        <input type="hidden" name="type" value={ruleType} />
        {/* The scope, so the redirect lands on the same filtered view. */}
        {scope === null ? null : <input type="hidden" name="account" value={String(scope)} />}

        <div className="flex flex-wrap gap-3">
          <Field label={t("alerts.rule.name")} name="name" wide>
            <input
              id="name"
              name="name"
              required
              maxLength={200}
              className={FIELD_CLASS + " min-w-64"}
            />
          </Field>

          {instrumentScoped ? (
            <>
              <Field label={t("alerts.rule.account")} name="account_id">
                <select id="account_id" name="account_id" required className={FIELD_CLASS}>
                  {accounts.map((account) => (
                    <option key={account.account_id} value={String(account.account_id)}>
                      {account.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t("alerts.rule.reference")} name="ref">
                <select id="ref" name="ref" required className={FIELD_CLASS}>
                  {CREATABLE_REFERENCES.map((reference) => (
                    <option key={reference} value={reference}>
                      {t(`alerts.rule.reference.${reference}`)}
                    </option>
                  ))}
                </select>
              </Field>
            </>
          ) : (
            <>
              <Field label={t("alerts.rule.metric")} name="metric">
                <select id="metric" name="metric" required className={FIELD_CLASS}>
                  {CREATABLE_METRICS.map((metric) => (
                    <option key={metric} value={metric}>
                      {t(`alerts.rule.metric.${metric}`)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t("alerts.rule.comparator")} name="comparator">
                <select id="comparator" name="comparator" required className={FIELD_CLASS}>
                  {RULE_COMPARATORS.map((comparator) => (
                    <option key={comparator} value={comparator}>
                      {t(`alerts.rule.comparator.${comparator}`)}
                    </option>
                  ))}
                </select>
              </Field>
            </>
          )}

          <Field
            label={instrumentScoped ? t("alerts.rule.threshold_pct") : t("alerts.rule.threshold")}
            name="threshold"
          >
            <input
              id="threshold"
              name="threshold"
              required
              inputMode="decimal"
              pattern="[0-9]*[.]?[0-9]*"
              maxLength={32}
              // `?? undefined` and never `?? ""`: React treats an empty string as a
              // controlled empty value, and the field is uncontrolled here.
              defaultValue={riskDefault ?? undefined}
              className={FIELD_CLASS}
            />
          </Field>

          <Field label={t("alerts.rule.sustain")} name="sustain_seconds">
            <input
              id="sustain_seconds"
              name="sustain_seconds"
              inputMode="numeric"
              pattern="[0-9]*"
              defaultValue={instrumentScoped ? "60" : "0"}
              className={FIELD_CLASS}
            />
          </Field>
        </div>

        {instrumentScoped ? null : (
          <p className="text-sm text-fg-muted">{t("alerts.rule.threshold_unit")}</p>
        )}
        {/* Said only when it happened. A field pre-filled with no explanation is a
            number the reader has to decide whether to trust, and the answer -- that it
            is theirs -- is the whole point of having asked for it. */}
        {riskDefault === null ? null : (
          <p className="text-sm text-fg-muted">
            {t("alerts.rule.threshold_from_settings", { value: riskDefault })}
          </p>
        )}
        <p className="text-sm text-fg-muted">{t("alerts.rule.sustain_hint")}</p>
        <p className="text-sm text-fg-muted">{t("alerts.rule.name_hint")}</p>

        <div className="flex gap-2">
          {/* `buttonClass`, not a fourth hand-rolled copy of brief section 5's numbers.
              This one and the retire control below spelled out the height, the radius, the
              border and the focus ring by hand, which is the exact shape `Button.tsx`'s own
              docstring records going wrong once already -- a border on three controls and
              missing from the fourth. They also each dropped `font-medium` and the disabled
              treatment, so they were not the same control at two spellings, they were two
              different controls. */}
          <button type="submit" className={buttonClass("primary")}>
            {t("alerts.rule.submit")}
          </button>
          <Link
            href={scope === null ? "/alerts" : `/alerts?account=${scope}`}
            className={
              "inline-flex h-8 items-center rounded-control border border-control-edge px-3 " +
              "text-sm text-fg-muted hover:border-fg-muted hover:text-fg " +
              "focus-visible:outline-2 focus-visible:outline-offset-2 " +
              "focus-visible:outline-fg-interactive"
            }
          >
            {t("alerts.rule.cancel")}
          </Link>
        </div>
      </form>
    </div>
  );
}

/**
 * Retire one rule.
 *
 * A form rather than a link, because it writes. `ghost` treatment because it sits inside a
 * detail panel beside the acknowledge control and is the less common of the two.
 *
 * The hint under it says what retiring does, because the word is doing real work: this is
 * not a delete, the rule's history stays, and a reader who expects the row to vanish from
 * every report needs to know it will not.
 */
export function RetireButton({
  rule,
  scope,
  t,
}: {
  rule: string;
  scope: number | null;
  t: Translate;
}) {
  return (
    <form action={retireAlertRule} className="flex flex-col gap-1">
      <input type="hidden" name="rule" value={rule} />
      {scope === null ? null : <input type="hidden" name="account" value={String(scope)} />}
      {/* `w-fit` is kept as the one thing that is genuinely this button's own: it is the
          only child of a `flex-col`, so without it the control stretches the form's width.
          Everything else is section 5's and comes from `buttonClass`. */}
      <button type="submit" className={buttonClass("secondary", "w-fit")}>
        {t("alerts.rule.retire")}
      </button>
      <span className="text-sm text-fg-muted">{t("alerts.rule.retire_hint")}</span>
    </form>
  );
}

/**
 * The outcome of the last create or retire, as a sentence.
 *
 * Paired with the two forms the way `TxnOutcome` is paired with `TxnForm`, and reading
 * `ruleOutcomeKey` so an outcome this build does not recognise gets a vague sentence
 * rather than a blank. `role="status"` so it is announced -- most of these outcomes are
 * refusals, and a form that appears to do nothing is the failure that produces.
 */
export function RuleOutcome({ outcome, t }: { outcome: string | null; t: Translate }) {
  if (outcome === null) return null;
  return (
    <p role="status" className="rounded-control border border-border bg-surface p-2 text-sm">
      {t(ruleOutcomeKey(outcome))}
    </p>
  );
}

function typeHref(scope: number | null, ruleType: string): string {
  const query = new URLSearchParams();
  if (scope !== null) query.set("account", String(scope));
  query.set("add", "rule");
  query.set("rule_type", ruleType);
  return `/alerts?${query.toString()}`;
}

function Field({
  label,
  name,
  wide,
  children,
}: {
  label: string;
  name: string;
  wide?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={"flex flex-col gap-1 " + (wide === true ? "" : "w-40")}>
      <label className="label" htmlFor={name}>
        {label}
      </label>
      {children}
    </div>
  );
}

const FIELD_CLASS =
  "h-8 rounded-control border border-control-edge bg-page px-2 text-sm " +
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive";
