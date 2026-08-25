import Link from "next/link";

import { addInstrument } from "../../app/actions";
import type { Translate } from "../../lib/i18n";
import {
  assetClassKey,
  backfillKey,
  createdRow,
  isChoice,
  outcomeKey,
  pendingFeedKey,
  venueHref,
} from "../../lib/instrument-form";
import type { Venue } from "../../lib/instrument-form";
import { Button } from "../primitives/Button";

/**
 * Add an instrument the seed never had.
 *
 * The other half of Unit 39: that form can only reach the sixteen instruments migrations
 * put there, and this is where the seventeenth comes from. Everything about its shape
 * follows the same two rules -- no client JavaScript, and every decision in a pure module
 * `vitest` can reach.
 *
 * ## The venue selector is links, for the same reason the kind selector is
 *
 * Choosing a venue changes which asset classes and which currencies are offered, and with
 * no script there is nothing to redraw them. So the venue is a URL parameter and picking
 * one is a navigation.
 *
 * ## A one-option control is not a control
 *
 * A US venue quotes in USD and carries equities and ETFs; `CRYPTO` quotes in two
 * currencies and carries one class. So the same two controls are a real choice on one
 * venue and a fixed value on the other, and rendering a single option as a `<select>`
 * would be offering something whose every activation does nothing -- the rule this repo
 * applied to a table row that linked nowhere and to the `1H` range. A fixed value renders
 * as text plus a hidden field, which also keeps the post shape identical between the two.
 *
 * ## There is no source field, and there is no idempotency key
 *
 * Both aliases come from the venue -- `domain/venues.aliases_for` -- because a caller able
 * to name a source is a caller able to contradict the venue, and the resulting row would
 * be an instrument aliased to a feed that does not carry it. And unlike the transaction
 * form there is no hidden key: `(exchange, display_symbol)` is the instrument's identity,
 * so the table is the deduplication and a second press answers `already_exists`.
 */
export function InstrumentForm({
  venues,
  venue,
  scope,
  t,
}: {
  venues: readonly Venue[];
  venue: Venue;
  scope: number | null;
  t: Translate;
}) {
  return (
    <div className="flex flex-col gap-3">
      <nav className="flex flex-wrap gap-1.5" aria-label={t("instrument.add.venue.label")}>
        {venues.map((offered) => (
          <Link
            key={offered.exchange}
            href={venueHref("/holdings", scope, offered.exchange)}
            aria-current={offered.exchange === venue.exchange ? "page" : undefined}
            className={
              "inline-flex h-8 items-center rounded-control border px-3 text-sm " +
              "focus-visible:outline-2 focus-visible:outline-offset-2 " +
              "focus-visible:outline-fg-interactive " +
              (offered.exchange === venue.exchange
                ? "border-fg bg-fg text-page"
                : "border-control-edge text-fg-muted hover:border-fg-muted hover:text-fg")
            }
          >
            {offered.exchange}
          </Link>
        ))}
      </nav>

      <form action={addInstrument} className="flex flex-col gap-3">
        <input type="hidden" name="exchange" value={venue.exchange} />
        {scope === null ? null : <input type="hidden" name="account" value={String(scope)} />}

        <div className="flex flex-wrap gap-3">
          <Field label={t("instrument.add.field.symbol")} name="display_symbol">
            <input
              id="display_symbol"
              type="text"
              name="display_symbol"
              required
              maxLength={32}
              placeholder={t("instrument.add.placeholder.symbol")}
              className={FIELD_CLASS}
            />
          </Field>

          <Field label={t("instrument.add.field.name")} name="name" wide>
            <input
              id="name"
              type="text"
              name="name"
              maxLength={200}
              placeholder={t("instrument.add.placeholder.name")}
              className={FIELD_CLASS + " min-w-64"}
            />
          </Field>

          <Field label={t("instrument.add.field.asset_class")} name="asset_class">
            <Options
              name="asset_class"
              options={venue.asset_classes}
              label={(value) => t(assetClassKey(value))}
            />
          </Field>

          <Field label={t("instrument.add.field.currency")} name="currency">
            <Options name="currency" options={venue.currencies} label={(value) => value} />
          </Field>
        </div>

        <label className="flex items-center gap-2 text-sm text-fg">
          {/* Checked by default, so the default travels as a submitted value and an
              absent field only ever means somebody unticked it -- the one place in this
              codebase where a missing field legitimately carries meaning. */}
          <input type="checkbox" name="streamed" defaultChecked className="accent-fg" />
          {t("instrument.add.streamed", { feed: venue.stream_src })}
        </label>

        <p className="text-sm text-fg-muted">
          {t("instrument.add.sources", { stream: venue.stream_src, bars: venue.bar_src })}
        </p>

        <div>
          <Button type="submit" variant="secondary">
            {t("instrument.add.submit")}
          </Button>
        </div>
      </form>
    </div>
  );
}

/**
 * What happened to the last create, rendered where the form was.
 *
 * Its own component for the reason `TxnOutcome` is: a **created** instrument closes the
 * form, so a banner living inside it would only ever show refusals.
 *
 * Up to three sentences, and they are three because they are separately true. What
 * happened; whether a history was scheduled; and whether the tick feed is waiting on a
 * streamer restart. Collapsing them would make "created" mean things it does not -- an
 * `already_exists` schedules nothing and a bars-only instrument has no feed to wait for.
 */
export function InstrumentOutcome({
  outcome,
  enqueued,
  liveAfterRestart,
  t,
}: {
  outcome: string;
  enqueued: boolean;
  liveAfterRestart: boolean;
  t: Translate;
}) {
  const created = createdRow(outcome);
  const backfill = backfillKey(outcome, enqueued);
  const pending = pendingFeedKey(outcome, liveAfterRestart);
  return (
    <div
      className={
        "border-l-2 py-1 pl-3 " +
        // Structural, never hue: on this page green and red mean gain and loss.
        (created ? "border-fg-muted" : "border-fg-stale")
      }
    >
      <p className={"text-sm " + (created ? "text-fg" : "text-fg-muted")}>
        {t(outcomeKey(outcome))}
      </p>
      {backfill === null ? null : <p className="mt-1 text-sm text-fg-muted">{t(backfill)}</p>}
      {pending === null ? null : <p className="mt-1 text-sm text-fg-muted">{t(pending)}</p>}
    </div>
  );
}

const FIELD_CLASS =
  "h-8 rounded-control border border-control-edge bg-page px-2 text-sm " +
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive";

/**
 * A closed vocabulary as a control, or as a fact.
 *
 * `isChoice` decides, in `lib/instrument-form.ts`, so the rule is testable: a single
 * option is a value rather than a decision, and a `<select>` holding one is a control
 * whose activation cannot change anything.
 */
function Options({
  name,
  options,
  label,
}: {
  name: string;
  options: readonly string[];
  label: (value: string) => string;
}) {
  if (!isChoice(options)) {
    const only = options[0] ?? "";
    return (
      <>
        <input type="hidden" name={name} value={only} />
        <p id={name} className="flex h-8 items-center text-sm text-fg">
          {label(only)}
        </p>
      </>
    );
  }
  return (
    <select id={name} name={name} required className={FIELD_CLASS}>
      {options.map((value) => (
        <option key={value} value={value}>
          {label(value)}
        </option>
      ))}
    </select>
  );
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
