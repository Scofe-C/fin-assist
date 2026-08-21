import type { Translate } from "../../lib/i18n";
import {
  type Facts,
  type Figure,
  FIGURE_SECTIONS,
  coverageLabel,
  coverageState,
  fieldKey,
  figureState,
  focusKey,
  focusState,
  isRefusal,
  reasonKey,
  withheldByReason,
  withheldLabel,
} from "../../lib/reports-view";
import { fmtPct } from "../../lib/money";
import { Panel } from "../ui/Panel";
import { FigureValue } from "./Figure";

/**
 * One frozen report, rendered. Shared by the detail page and the printable view,
 * which is the reason it is a component rather than JSX inside a page.
 *
 * ## Figures are a description list, not a table
 *
 * Every section here is label-and-value pairs, which is what `<dl>` is. It also
 * sidesteps the rule that a table cell may never hold a sentence and may never span
 * columns: there are no cells to span. `attribution` is the one genuinely tabular
 * section -- one row per holding, three figures each -- so it is the one `<table>`.
 *
 * ## The coverage header is above everything, unconditionally
 *
 * `page-reports.md` calls it this page's most important element, and Block 07
 * section 2.2 point 4 requires the report to say so at the top when coverage is
 * below 0.9. It is above the narrative as well as above the figures, because a
 * reader who stops after the first paragraph has still been told.
 */

/**
 * The P&L figures that are a direction rather than an amount.
 *
 * A set rather than "everything in the pnl block", because two of that block's six
 * fields are memo lines: dividends received and fees paid are magnitudes with a
 * fixed sign by definition, and colouring a fee green for being positive would say
 * it helped.
 */
const SIGNED_PNL = new Set(["total", "realized", "unrealized_change"]);

function Fact({
  section,
  field,
  figure,
  currency,
  t,
  signed,
}: {
  section: string;
  field: string;
  figure: Figure;
  currency: string;
  t: Translate;
  signed?: boolean;
}) {
  return (
    <div>
      <dt className="label">{t(fieldKey(section, field))}</dt>
      <dd className="mt-0.5">
        <FigureValue
          section={section}
          field={field}
          figure={figure}
          currency={currency}
          t={t}
          signed={signed}
        />
      </dd>
    </div>
  );
}

/**
 * "N of M trading sessions priced", and the count comes from the backend.
 *
 * The first version derived it as `sessions_count - missing_bars.length`, which is
 * wrong by a category: `missing_bars` is `series.incomplete`, and that field's own
 * docstring says it is **the instruments** that withheld at least one day. The page
 * was subtracting a number of holdings from a number of sessions and printing the
 * result as the element `page-reports.md` calls the most important on it. It read
 * correctly only because both were empty on every report that existed.
 *
 * `covered_sessions` arrived in facts 1.1.0 for that reason. A document written
 * under 1.0.0 does not carry it -- that is what a minor bump means -- so the
 * fallback states the ratio alone rather than reconstructing a count, because a
 * count nobody computed is exactly what this fixed.
 */
export function CoverageHeader({ facts, t }: { facts: Facts; t: Translate }) {
  const quality = facts.data_quality as { missing_bars: string[] };
  const state = coverageState(facts.data_quality.coverage as Figure);
  const ratio = figureState(facts.data_quality.coverage as Figure);
  const label = coverageLabel(facts, ratio.kind === "value" ? fmtPct(ratio.value) : "");

  return (
    <div className="space-y-1">
      <p className={state === "partial" ? "text-sm font-semibold" : "label"}>
        {t(label.key, label.params)}
      </p>
      {facts.period.partial ? (
        <p className="label">{t("reports.coverage.partial_period")}</p>
      ) : null}
      {quality.missing_bars.length > 0 ? (
        <p className="label">
          {t("reports.coverage.incomplete_instruments", {
            symbols: quality.missing_bars.join(", "),
          })}
        </p>
      ) : null}
    </div>
  );
}

/**
 * What reading this report was written for, when that changed anything.
 *
 * Block 07 section 3.5 lets one preference decide which figures a weekly report
 * states, so two reports of the same period kind can legitimately carry different
 * fields. Without this line the difference has no explanation anywhere on the page,
 * and a reader comparing two weeks would be comparing documents shaped by something
 * invisible.
 *
 * Structural, not coloured: a reading preference is not a direction of money, and
 * hue on this page means one thing only.
 *
 * Renders nothing at all for a document written before facts 1.2.0. That absence is
 * honest -- there was no decision to report -- and it is the third arm of a state
 * `lib/reports-view.focusState` keeps as three, because "no preference was applied"
 * and "this document predates preferences" are different claims about a frozen
 * artefact.
 */
export function FocusNote({ facts, t }: { facts: Facts; t: Translate }) {
  const state = focusState(facts);
  if (state.kind === "absent") return null;
  return (
    <p className="label">
      {state.kind === "applied"
        ? t("reports.prose.focus.applied", { focus: t(focusKey(state.focus)) })
        : t("reports.prose.focus.default")}
    </p>
  );
}

function Attribution({
  facts,
  currency,
  t,
}: {
  facts: Facts;
  currency: string;
  t: Translate;
}) {
  if (facts.attribution.length === 0) return null;
  return (
    <Panel title={t("reports.section.attribution")}>
      <table className="w-full text-sm">
        <thead>
          <tr className="label text-left">
            <th scope="col">{t("reports.field.attribution.symbol")}</th>
            <th scope="col" className="text-right">
              {t("reports.field.attribution.contribution")}
            </th>
            <th scope="col" className="text-right">
              {t("reports.field.attribution.weight_avg")}
            </th>
            <th scope="col" className="text-right">
              {t("reports.field.attribution.return")}
            </th>
          </tr>
        </thead>
        <tbody>
          {facts.attribution.map((row) => (
            <tr key={row.symbol}>
              <th scope="row" className="mono text-left font-normal">
                {row.symbol}
              </th>
              {/* Signed, and these are the only figures on the page that are: a
                  contribution and a period return are directions of money, which is
                  the one thing hue is allowed to encode. */}
              <td className="text-right">
                <FigureValue
                  section="attribution"
                  field="contribution"
                  figure={row.contribution as Figure}
                  currency={currency}
                  t={t}
                  signed
                />
              </td>
              <td className="text-right">
                <FigureValue
                  section="attribution"
                  field="weight_avg"
                  figure={row.weight_avg as Figure}
                  currency={currency}
                  t={t}
                />
              </td>
              <td className="text-right">
                <FigureValue
                  section="attribution"
                  field="return"
                  figure={row.return as Figure}
                  currency={currency}
                  t={t}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function Alerts({ facts, t }: { facts: Facts; t: Translate }) {
  const block = facts.alerts as unknown;
  if (isRefusal(block)) {
    return (
      <Panel title={t("reports.section.alerts")}>
        <p className="label">{t(reasonKey(block.reason))}</p>
      </Panel>
    );
  }
  const fired = block as { fired: number; unresolved: { rule_key: string; symbol: string | null }[] };
  return (
    <Panel title={t("reports.section.alerts")}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <div>
          <dt className="label">{t("reports.field.alerts.fired")}</dt>
          {/* A measurement, and zero is the answer rather than the absence of one.
              The refusal branch above is a different claim entirely, and the two
              being one line apart in this file is the point of the section. */}
          <dd className="num mt-0.5">{String(fired.fired)}</dd>
        </div>
      </dl>
      {fired.unresolved.length === 0 ? (
        <p className="label mt-2">{t("reports.field.alerts.none")}</p>
      ) : (
        <ul className="mt-2 space-y-0.5">
          {fired.unresolved.map((entry) => (
            <li key={`${entry.rule_key}:${entry.symbol ?? ""}`} className="label">
              <span className="mono">{entry.rule_key}</span>
              {entry.symbol ? <span className="mono ml-2">{entry.symbol}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Positions({ facts, t }: { facts: Facts; t: Translate }) {
  const { count_end: countEnd } = facts.positions;
  const opened = facts.positions.opened as { symbol: string }[];
  const closed = facts.positions.closed as { symbol: string }[];
  return (
    <Panel title={t("reports.section.positions")}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <div>
          <dt className="label">{t("reports.field.positions.count_end")}</dt>
          <dd className="num mt-0.5">{String(countEnd)}</dd>
        </div>
      </dl>
      {opened.length === 0 && closed.length === 0 ? (
        <p className="label mt-2">{t("reports.field.positions.none")}</p>
      ) : (
        <ul className="mt-2 space-y-0.5">
          {opened.map((item) => (
            <li key={`o:${item.symbol}`} className="label">
              {t("reports.field.positions.opened")} <span className="mono">{item.symbol}</span>
            </li>
          ))}
          {closed.map((item) => (
            <li key={`c:${item.symbol}`} className="label">
              {t("reports.field.positions.closed")} <span className="mono">{item.symbol}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/**
 * What this report does not say, once per cause.
 *
 * Grouped rather than repeated beside each figure, because the reasons repeat: five
 * risk metrics share `metric_not_computed` and three unrelated fields share
 * `not_implemented`. Saying it eleven times would hide that they are three things,
 * and only one of the three is something anybody can act on.
 */
export function WithheldList({ facts, t }: { facts: Facts; t: Translate }) {
  const groups = withheldByReason(facts);
  if (groups.length === 0) return null;
  return (
    <Panel title={t("reports.section.withheld")}>
      <dl className="space-y-2">
        {groups.map((group) => (
          <div key={group.reason}>
            <dt className="text-sm">
              {group.fields
                .map((field) => {
                  const label = withheldLabel(field);
                  return label.section
                    ? `${t(label.section)}: ${t(label.field)}`
                    : t(label.field);
                })
                .join(", ")}
            </dt>
            <dd className="label mt-0.5">{t(reasonKey(group.reason))}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

export function ReportBody({ facts, t }: { facts: Facts; t: Translate }) {
  const currency = facts.base_currency;
  const prev = facts.prev_period as unknown;

  return (
    <div className="space-y-4">
      {FIGURE_SECTIONS.map((section) => (
        <Panel key={section} title={t(`reports.section.${section}`)}>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 lg:grid-cols-5">
            {Object.entries(facts[section] as Record<string, Figure>).map(([field, figure]) => (
              <Fact
                key={field}
                section={section}
                field={field}
                figure={figure}
                currency={currency}
                t={t}
                // Three figures on this page are directions of money and the rest
                // are magnitudes. Signing the whole P&L block was the first version
                // and rendering it showed why it is wrong: a fee is a cost, never a
                // direction, and `+0.00 USD` against a period with no dividends
                // asserts a direction on a zero. `value` holds magnitudes and `risk`
                // holds statistics; a signed volatility would be a category error
                // rendered in colour.
                signed={section === "pnl" && SIGNED_PNL.has(field)}
              />
            ))}
          </dl>
          {section === "pnl" ? <p className="label mt-2">{t("reports.memo")}</p> : null}
        </Panel>
      ))}

      <Attribution facts={facts} currency={currency} t={t} />
      <Alerts facts={facts} t={t} />
      <Positions facts={facts} t={t} />

      <Panel title={t("reports.section.prev_period")}>
        {isRefusal(prev) ? (
          <p className="label">{t(reasonKey(prev.reason))}</p>
        ) : (
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
            {Object.entries(prev as Record<string, Figure>).map(([field, figure]) => (
              <Fact
                key={field}
                section="prev_period"
                field={field}
                figure={figure}
                currency={currency}
                t={t}
                signed={field === "pnl_total"}
              />
            ))}
          </dl>
        )}
      </Panel>

      <WithheldList facts={facts} t={t} />
    </div>
  );
}

/** Whether the data-quality block itself had anything to refuse. Used by the header. */
export function coverageIsStated(facts: Facts): boolean {
  return figureState(facts.data_quality.coverage as Figure).kind === "value";
}
