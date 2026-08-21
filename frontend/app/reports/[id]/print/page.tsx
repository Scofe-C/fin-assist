import { CoverageHeader, FocusNote, ReportBody } from "../../../../components/reports/ReportBody";
import { dateOnlyUtc } from "../../../../lib/board";
import { translator } from "../../../../lib/i18n";
import { currentLocale } from "../../../../lib/locale";
import { proseState, reportReasonKey } from "../../../../lib/reports-view";
import { readReport } from "../../../../lib/server/reports";

/**
 * The printable view: one report, no shell, no navigation, no controls.
 *
 * ## Why a route and not a print stylesheet on the detail page
 *
 * A stylesheet would have to hide the nav rail, the Ask rail, the scope switcher,
 * the download buttons and the back link -- five `@media print` rules that nothing
 * exercises, in a file whose failures are invisible until somebody prints. A route
 * that renders only the document has none of those, and it is a URL a person can
 * open and check.
 *
 * There is deliberately **no PDF dependency**. `page-reports.md` refuses one
 * outright and the image budget is the reason; the browser already has a PDF
 * exporter and it is the one the reader chose.
 *
 * ## It carries the coverage header, and that is not optional
 *
 * `page-reports.md`'s one acceptance that survived the archive-versus-explorer
 * decision intact: an export that drops its own coverage statement is read later,
 * out of context, with its gaps invisible. The same applies to the CSV, which
 * leads with the period frame for the same reason.
 *
 * ## It shares `ReportBody` with the detail page
 *
 * Not a second rendering. A printable view that computed its own figures would be
 * a second place for the display rules to live, and the failure mode is that the
 * paper version and the screen version quietly disagree -- discovered by whoever
 * files the paper one.
 *
 * `force-dynamic` because `next build` runs with no API reachable.
 */
export const dynamic = "force-dynamic";

export default async function PrintableReport({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);
  const { id } = await params;
  const result = await readReport(id);

  if (!result.ok) {
    return <main className="p-6 text-sm">{t("reports.unreachable")}</main>;
  }
  const report = result.data;
  if (!report.available || report.report === null || report.facts === null) {
    return (
      <main className="p-6 text-sm">{t(reportReasonKey(report.unavailable_kind))}</main>
    );
  }

  const summary = report.report;
  const facts = report.facts;
  const prose = proseState(summary);

  return (
    <main className="mx-auto max-w-3xl space-y-4 p-6">
      <header className="space-y-1">
        <h1 className="text-lg font-semibold">
          {t("reports.print.title", {
            kind: t(`reports.kind.${summary.period_kind}`),
            start: dateOnlyUtc(summary.period_start),
            end: dateOnlyUtc(summary.period_end),
          })}
        </h1>
        <CoverageHeader facts={facts} t={t} />
        <FocusNote facts={facts} t={t} />
      </header>

      {report.narrative ? (
        <section>
          {report.narrative.text.split(/\n{2,}/).map((paragraph, index) => (
            <p key={index} className="mt-2 text-sm first:mt-0">
              {paragraph}
            </p>
          ))}
        </section>
      ) : (
        <p className="text-fg-muted text-sm">{t(`reports.prose.${prose}.body`)}</p>
      )}

      <ReportBody facts={facts} t={t} />
    </main>
  );
}
