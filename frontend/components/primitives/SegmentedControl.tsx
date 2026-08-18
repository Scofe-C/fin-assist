/**
 * A segmented control whose unavailable segments are still answerable.
 *
 * Brief section 5: an active segment is filled `--fg` with `--page` text, and a
 * segment **whose data does not exist takes a dashed border** and stays clickable,
 * answering with the reason.
 *
 * That last part is the whole reason this is not four buttons. A `disabled` segment
 * says nothing: a user pressing `1M` and getting no response cannot tell an empty
 * `daily_bar` from a broken page, and the fix for each is different. So an
 * unavailable segment is a live control that reports why -- "needs daily history,
 * not collected yet" -- which is the same discipline the rest of this codebase
 * applies to a refusal.
 *
 * `reason` is a message key rather than prose, because it is user-facing copy and
 * user-facing copy lives in the catalogue.
 */

import type { Translate } from "../../lib/i18n";

export type Segment = {
  value: string;
  /** Message key for the visible label. */
  labelKey: string;
  /** Message key for why this segment has no data. Present means unavailable. */
  reasonKey?: string;
};

export function SegmentedControl({
  segments,
  value,
  onSelect,
  onUnavailable,
  t,
  label,
}: {
  segments: readonly Segment[];
  value: string;
  onSelect: (value: string) => void;
  /** Called with the reason key instead of `onSelect`, for an unavailable segment. */
  onUnavailable: (reasonKey: string) => void;
  t: Translate;
  /** Accessible group name. A bare row of buttons has no name at all. */
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-control border border-control-edge">
      {segments.map((segment) => {
        const unavailable = segment.reasonKey !== undefined;
        const active = segment.value === value;
        return (
          <button
            key={segment.value}
            type="button"
            aria-pressed={active}
            // Not `aria-disabled`: it is genuinely operable and genuinely answers.
            title={unavailable ? t(segment.reasonKey as string) : undefined}
            onClick={() =>
              unavailable ? onUnavailable(segment.reasonKey as string) : onSelect(segment.value)
            }
            className={
              // The divider between segments, at the same weight as the outer boundary: a
              // hairline here would leave a reader unable to see where one segment ends,
              // which matters more in a control than between two table rows.
              "h-8 border-r border-control-edge px-3 text-sm font-medium last:border-r-0 " +
              "first:rounded-l-control last:rounded-r-control " +
              "focus-visible:outline-2 focus-visible:outline-offset-2 " +
              "focus-visible:outline-fg-interactive " +
              (active
                ? "bg-fg text-page"
                : unavailable
                  ? "border-dashed text-fg-subtle"
                  : "text-fg hover:text-fg")
            }
          >
            {t(segment.labelKey)}
          </button>
        );
      })}
    </div>
  );
}
