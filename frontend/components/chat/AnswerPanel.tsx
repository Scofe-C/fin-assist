"use client";

import type { components } from "../../lib/api-types";
import type { Translate } from "../../lib/i18n";

export type ChatAnswer = components["schemas"]["ChatAnswerOut"];

/**
 * The answer, or the honest absence of one.
 *
 * Four statuses arrive here and each renders differently, because collapsing any
 * two would be a lie the backend went to some trouble to avoid telling:
 *
 * - `answered` -- prose, and a footer saying what it cost and that it was checked
 * - `withheld` -- **no prose**, plus the findings. The text existed and did not
 *   verify; it is not shown, and it is not corrected into agreement either
 * - `failed` -- no prose and no findings, just what stopped the turn
 * - `running` -- reached only via the recovery path
 *
 * The footer is the point of the whole project made visible: a run id, a model, a
 * cost, and whether every figure in the text was found in a tool result.
 */
export function AnswerPanel({ answer, t }: { answer: ChatAnswer; t: Translate }) {
  return (
    <div className="space-y-3">
      {answer.status === "answered" && answer.text !== null ? (
        <p className="text-fg leading-relaxed whitespace-pre-wrap">{answer.text}</p>
      ) : null}

      {answer.status === "withheld" ? (
        <div className="space-y-1 border-l-2 border-fg-stale pl-3">
          <p className="text-fg text-sm font-semibold">{t("chat.withheld.title")}</p>
          <p className="text-fg-muted text-sm">{t("chat.withheld.body")}</p>
        </div>
      ) : null}

      {answer.status === "failed" ? (
        <div className="space-y-1 border-l-2 border-fg-stale pl-3">
          <p className="text-fg text-sm font-semibold">{t("chat.failed.title")}</p>
          {answer.reason ? <p className="text-fg-muted mono text-xs">{answer.reason}</p> : null}
        </div>
      ) : null}

      {answer.findings.length > 0 ? <Findings answer={answer} t={t} /> : null}

      <Footer answer={answer} t={t} />
    </div>
  );
}

/**
 * The rejected figures, and what the transcript actually held.
 *
 * The disputed number is shown deliberately, and never alone: "a number was not
 * sourced" is unactionable, while "$99,999.99 -- t1:quotes.0.price holds 61250.1"
 * carries its own correction. What is withheld is the sentence that asserted it.
 */
function Findings({ answer, t }: { answer: ChatAnswer; t: Translate }) {
  return (
    <table className="w-full text-xs">
      <thead>
        <tr className="border-border border-b text-left">
          <th className="label py-1 font-normal">{t("chat.findings.claim")}</th>
          <th className="label py-1 font-normal">{t("chat.findings.detail")}</th>
        </tr>
      </thead>
      <tbody>
        {answer.findings.map((finding, index) => (
          <tr key={`${finding.claim}-${index}`} className="border-border border-b last:border-0">
            <td className="mono text-fg py-1 pr-3 align-top whitespace-nowrap">
              {finding.claim}
            </td>
            <td className="text-fg-muted py-1 align-top">{finding.detail}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Footer({ answer, t }: { answer: ChatAnswer; t: Translate }) {
  const parts: string[] = [];
  if (answer.run_id !== null) parts.push(`${t("chat.footer.run")} ${answer.run_id}`);
  // Absent cost is not free cost. The column is only written when a run settles,
  // so a running turn has no cost yet rather than a cost of zero.
  parts.push(answer.cost_usd === null ? t("chat.footer.cost_unknown") : `$${answer.cost_usd}`);
  if (answer.tool_calls !== null) {
    parts.push(t("chat.footer.tools", { count: answer.tool_calls.length }));
  }

  return (
    <p className="label flex flex-wrap items-center gap-2">
      <span
        className={
          answer.verification === "passed"
            ? "text-fg"
            : answer.verification === "failed"
              ? "text-fg-stale"
              : "text-fg-subtle"
        }
      >
        {/* Text, and no hue. FRONTEND_BRIEF.md section 2: colour encodes one thing,
            the direction of money, and this used to be green for passed and red for
            failed -- which put the page's strongest signal on something that is not
            an amount. Verification separates by ink weight and by the word itself:
            full ink for a checked answer, the degraded ink for one that did not
            reconcile, subtle for a check that never ran.

            `--fg-stale` rather than a danger colour is also section 9's point about
            this state. Nothing failed; a claim was refused, and every answer this
            check has ever withheld was a correct one. */}
        {answer.verification === "passed" ? t("chat.verified") : null}
        {answer.verification === "failed" ? t("chat.verification_failed") : null}
        {answer.verification === "not_checked" ? t("chat.unverified") : null}
      </span>
      {parts.map((part) => (
        <span key={part} className="text-fg-subtle">
          {part}
        </span>
      ))}
    </p>
  );
}
