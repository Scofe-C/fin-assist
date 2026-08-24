import Link from "next/link";

import { CoverageHeader, FocusNote, ReportBody } from "../../../components/reports/ReportBody";
import { buttonClass } from "../../../components/primitives/Button";
import { AppShell } from "../../../components/shell/AppShell";
import { ChatRail } from "../../../components/shell/ChatRail";
import { ProposalCard } from "../../../components/settings/ProposalCard";
import { Panel } from "../../../components/ui/Panel";
import { scopeFromParam, scopeHref, dateOnlyUtc } from "../../../lib/board";
import type { Account } from "../../../lib/board";
import { translator } from "../../../lib/i18n";
import { currentLocale } from "../../../lib/locale";
import { collapsedPanels } from "../../../lib/panels-server";
import { decidedFrom, decisionOutcomeKey, orphanOutcome } from "../../../lib/proposals-view";
import { csvHref, printHref, proseState, reportReasonKey } from "../../../lib/reports-view";
import { fetchJson } from "../../../lib/server/api";
import { markProposalSeen, readPreferences } from "../../../lib/server/preferences";
import { readReport } from "../../../lib/server/reports";

/**
 * One report. `page-reports.md`, as corrected in Unit 29a.
 *
 * ## The order on the page is the order of trust
 *
 * Coverage first, then the prose, then the figures, then what is missing. The
 * coverage header is above the narrative and not beside the figures, because a
 * reader who stops after the first paragraph has still been told what the numbers
 * rest on -- which is the whole argument `page-reports.md` makes for that element.
 *
 * ## A withheld narrative is not an error state
 *
 * `facts_ready` means the figures are final and the prose either did not pass its
 * check against them or was never generated. Block 02 section 9 calls that the
 * report's core value rather than a degradation, so the page says the text is
 * absent and then renders the entire report underneath. Rendering an error would
 * tell a reader their finished report is broken.
 *
 * ## And, at the end, a question rather than a statement
 *
 * Block 07 section 3.3's second position for a proposal card, chosen because this is
 * the moment somebody is reading carefully. It is **after** the figures: a card asking
 * about the reader's own preferences is not part of what the report states, and above
 * the numbers it would make the report look like it was written to ask.
 *
 * The read is live rather than taken from `facts`. A report may be opened weeks after
 * it was frozen, and what is pending *now* is the only set worth showing -- a card for
 * a proposal that has since been answered on `/settings` would be a control that
 * cannot do anything. Its failure is swallowed with the rest of the page's optional
 * furniture: a report that renders without the card is a report.
 *
 * The printable view deliberately does not carry it. A confirm button on paper cannot
 * be pressed, and rendering *is* the write -- a print preview would spend the reader's
 * one first viewing on a page nobody read.
 *
 * `force-dynamic` because `next build` runs with no API reachable.
 */
export const dynamic = "force-dynamic";

export default async function Report({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);
  const collapsed = await collapsedPanels();
  const { id } = await params;
  const query = await searchParams;

  const accountsResult = await fetchJson<Account[]>("/v1/accounts");
  const accounts = accountsResult.ok ? accountsResult.data : [];
  const scope = scopeFromParam(query.account, accounts);

  const result = await readReport(id);
  // Beside the report rather than after it: two reads that answer independently,
  // the shape `lib/server/holding.ts` established. A pending proposal is not a
  // reason to wait for the document, and a missing document is not a reason to
  // forget the question.
  const decided = decidedFrom(query);

  const back = (
    <Link href={scopeHref("/reports", scope)} className="label">
      {t("reports.back")}
    </Link>
  );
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

  if (!result.ok) {
    return shell(
      <Panel title={t("reports.title")} meta={back}>
        <p className="text-fg text-sm">{t("reports.unreachable")}</p>
        <p className="mono text-fg-subtle mt-1 text-xs">
          {result.status === 0 ? result.detail : `${result.status} ${result.detail}`}
        </p>
      </Panel>
    );
  }

  const report = result.data;
  if (!report.available || report.report === null || report.facts === null) {
    // A **200 with a token**, which is why this branch exists at all: a 404 body
    // would have arrived as `unknown` and this page would be telling causes apart
    // by reading English prose.
    return shell(
      <Panel title={t("reports.title")} meta={back}>
        <p className="text-fg text-sm">{t(reportReasonKey(report.unavailable_kind))}</p>
      </Panel>
    );
  }

  const summary = report.report;
  const facts = report.facts;
  // Read here rather than above the refusal branches: a report this build cannot show
  // is not a place to ask a question, and the write below would then be marking a card
  // nobody was shown.
  const preferences = await readPreferences();
  const proposals = preferences.ok ? preferences.data.proposals : [];
  // After the render decision and before the return, which is `/settings`' ordering
  // and section 3.3c's rule: for a proposal, being seen is being rendered.
  for (const proposal of proposals) await markProposalSeen(proposal.id);
  const orphaned = orphanOutcome(
    decided,
    proposals,
    preferences.ok ? preferences.data.preferences.map((pref) => pref.key) : [],
  );
  const prose = proseState(summary);
  const title = `${t(`reports.kind.${summary.period_kind}`)} ${dateOnlyUtc(summary.period_start)}`;

  return shell(
    <div className="space-y-3">
      <Panel title={title} meta={back}>
        <CoverageHeader facts={facts} t={t} />
        <div className="mt-3 flex flex-wrap gap-2">
          {/* A plain anchor rather than `<Link>`: this is a download, not a
              navigation, and Next's router would try to render the response. */}
          <a href={csvHref(summary.id)} className={buttonClass("secondary")}>
            {t("reports.export.csv")}
          </a>
          <Link href={printHref(summary.id)} className={buttonClass("secondary")}>
            {t("reports.export.print")}
          </Link>
        </div>
        <p className="label mt-2">{t("reports.export.note")}</p>
      </Panel>

      <Panel
        title={t("reports.prose.heading")}
        meta={<span className="label">{t(`reports.prose.${prose}`)}</span>}
      >
        {/* Above the prose, not below it. The focus shaped which figures exist as
            well as how they are described, so a reader meets it before the first
            sentence rather than after the model attribution -- where it read as part
            of the provenance. */}
        <FocusNote facts={facts} t={t} />
        {report.narrative ? (
          <>
            {/* Split on blank lines rather than rendered as one block. The prompt
                asks for three paragraphs and the first two are what the email
                carries, so the boundaries are load-bearing rather than cosmetic.
                Never `dangerouslySetInnerHTML`: this is model output. */}
            {report.narrative.text.split(/\n{2,}/).map((paragraph, index) => (
              <p key={index} className="text-fg mt-2 text-sm first:mt-0">
                {paragraph}
              </p>
            ))}
            <p className="label mt-3">
              {t("reports.prose.written_by", {
                model: report.narrative.model,
                prompt: report.narrative.prompt_version,
                version: String(report.narrative.version),
              })}
            </p>
          </>
        ) : (
          <p className="text-fg-muted text-sm">{t(`reports.prose.${prose}.body`)}</p>
        )}
      </Panel>

      <ReportBody facts={facts} t={t} />

      {orphaned === null ? null : (
        <p className="text-fg max-w-prose text-sm" role="status">
          {t(decisionOutcomeKey(orphaned))}
        </p>
      )}

      {proposals.map((proposal) => (
        <ProposalCard
          key={proposal.id}
          proposal={proposal}
          decided={decided}
          accountId={scope}
          reportId={summary.id.toString()}
          t={t}
        />
      ))}
    </div>
  );
}
