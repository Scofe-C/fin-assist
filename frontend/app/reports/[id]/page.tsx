import Link from "next/link";

import { CoverageHeader, FocusNote, ReportBody } from "../../../components/reports/ReportBody";
import { buttonClass } from "../../../components/primitives/Button";
import { AppShell } from "../../../components/shell/AppShell";
import { ChatRail } from "../../../components/shell/ChatRail";
import { Panel } from "../../../components/ui/Panel";
import { scopeFromParam, scopeHref, dateOnlyUtc } from "../../../lib/board";
import type { Account } from "../../../lib/board";
import { translator } from "../../../lib/i18n";
import { currentLocale } from "../../../lib/locale";
import { collapsedPanels } from "../../../lib/panels-server";
import { csvHref, printHref, proseState, reportReasonKey } from "../../../lib/reports-view";
import { fetchJson } from "../../../lib/server/api";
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
    </div>
  );
}
