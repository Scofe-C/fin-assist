import { CHIP_TREATMENTS, capabilityLabelKey, chipKind, snapshotState } from "../../lib/alerts-view";
import type { AlertRow } from "../../lib/alerts-view";
import type { Translate } from "../../lib/i18n";

/**
 * One alert's state, as one of eight treatments that survive a greyscale conversion.
 *
 * Deliberately **not** `StatusToken`. That primitive is the closed set of section 6 and its
 * job is to stand where a figure would have been -- "a token goes in the column whose value
 * it replaces". An alert state is a value, not the absence of one, so it is a different
 * closed set with a different job, and merging the two would put `unavailable` and `firing`
 * on the same scale.
 *
 * Everything that distinguishes the eight is structural: border style, fill weight, glyph,
 * and the label. No hue at all -- section 2 reserves that channel for the direction of
 * money, and a state machine's position is not a direction of money. `CHIP_TREATMENTS` is a
 * value in `lib/alerts-view.ts` rather than eight class strings here, so
 * `tests/alerts-view.test.ts` can assert the eight are pairwise distinct; criterion 1 is
 * not something a geometry probe can check.
 */
export function StateChip({
  row,
  t,
  title,
}: {
  row: AlertRow;
  t: Translate;
  /**
   * The backend's own diagnostic. English in a Chinese UI deliberately, so it lives in a
   * `title` while the visible copy is translated -- the same split `StatusToken` makes.
   */
  title?: string;
}) {
  const kind = chipKind(row);
  const treatment = CHIP_TREATMENTS[kind];
  // Three tokens share one treatment, and the label is what tells them apart. Reaching for
  // `treatment.labelKey` here would print "no evaluator yet" for all three and lose the
  // distinction between waiting for a module and waiting for a trading calendar.
  const labelKey = kind === "no_evaluator" ? capabilityLabelKey(row) : treatment.labelKey;
  const snapshot = snapshotState(row);

  return (
    <span
      className={`inline-flex items-baseline gap-1.5 rounded px-2 py-0.5 text-xs ${treatment.className}`}
      title={title}
    >
      {/* `aria-hidden` because the label beside it already says the same thing, and a
          screen reader announcing "white circle quiet" is worse than "quiet". The glyph is
          for the reader who can see it and cannot distinguish the fills. */}
      <span aria-hidden="true">{t(treatment.glyphKey)}</span>
      <span>{t(labelKey ?? treatment.labelKey)}</span>
      {/* Criterion 2. Without the snapshot, a provider blip looks like a reset: the chip
          says the machine is frozen and says nothing about what it was doing, so a PENDING
          timer that is still running reads as gone. */}
      {snapshot === null ? null : (
        <span className="opacity-70">{t("alerts.snapshot", { state: snapshot })}</span>
      )}
    </span>
  );
}
