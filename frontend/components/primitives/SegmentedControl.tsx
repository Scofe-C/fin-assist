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
 *
 * ## Two renderings, one set of numbers
 *
 * `hrefFor` makes each segment a `<Link>` instead of a `<button>`, which is what the
 * holdings page's freshness filter needs: the filter lives in the URL so a view is
 * shareable, and the correct element for "go somewhere" is an anchor. Without this the
 * page would have hand-rolled the same border, height and fill a second time -- which is
 * exactly how the top bar ended up with a border on three controls and missing from the
 * fourth, and is why `buttonClass` is exported for the same reason.
 *
 * The branch is real rather than cosmetic: this file has no `"use client"`, so in the link
 * rendering nothing constructs an event handler at all, and a **server** component can use
 * it. The callback rendering can only be used from a client component, as before.
 *
 * ## The third rendering: a submit button per segment
 *
 * Added in Unit 30b for `/settings`, where choosing a segment is a **write** rather
 * than navigation. A link would have to encode the write in a URL a crawler could
 * follow, and a callback would cost the page its zero-JavaScript property -- so the
 * segments become `<button type="submit" name=... value=...>` inside a form the
 * caller owns, which is the same mechanism the palette control already uses.
 *
 * It is here rather than hand-rolled beside the form for the reason the paragraph
 * above gives: the border, the height and the fill are one set of numbers, and the
 * top bar has already been through what happens when they are written twice.
 */

import Link from "next/link";

import type { Translate } from "../../lib/i18n";

export type Segment = {
  value: string;
  /** Message key for the visible label. */
  labelKey: string;
  /** Message key for why this segment has no data. Present means unavailable. */
  reasonKey?: string;
};

/**
 * Section 5's numbers, in one place, so the two renderings below cannot drift.
 *
 * The divider between segments is at the same weight as the outer boundary: a hairline
 * here would leave a reader unable to see where one segment ends, which matters more in a
 * control than it does between two table rows.
 */
function segmentClass(active: boolean, unavailable: boolean): string {
  return (
    "inline-flex h-8 items-center border-r border-control-edge px-3 text-sm font-medium " +
    "last:border-r-0 first:rounded-l-control last:rounded-r-control " +
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive " +
    (active
      ? "bg-fg text-page"
      : unavailable
        ? // The dash carries "unavailable" and the ink must still carry the label. This was
          // `text-fg-subtle`, measured at **2.81:1** against `--surface` in light mode --
          // below even the 3:1 large-text allowance -- and it was reported as the two
          // segments not existing: "why are there W M Y but no H and D". They were rendered.
          //
          // This is a call-site fix and it stays one. On a control the label *is* the
          // identity -- a reader who cannot read `1H` cannot press it, and the dash says
          // only that something is unavailable, never which range -- so the bar here is
          // 1.4.3's 4.5:1 for text, which `--fg-muted` clears at 6.48:1 light and 6.72:1
          // dark.
          //
          // `--fg-subtle` has since been raised to 3.36:1, and that does **not** make it
          // usable here: 3.36 is a floor for non-text, and this is text. Two problems
          // shared one symptom -- the token was below every threshold, and this call site
          // was reaching for de-emphasis where it needed a label -- and fixing one was
          // never going to fix the other.
          "border-dashed text-fg-muted"
        : "text-fg hover:text-fg")
  );
}

export function SegmentedControl({
  segments,
  value,
  hrefFor,
  onSelect,
  onUnavailable,
  submitName,
  t,
  label,
}: {
  segments: readonly Segment[];
  value: string;
  /** Renders each segment as a link. One of the three renderings. */
  hrefFor?: (value: string) => string;
  onSelect?: (value: string) => void;
  /**
   * Renders each segment as a submit button carrying this field name. The caller
   * supplies the surrounding `<form>`; nothing here knows where it posts.
   */
  submitName?: string;
  /** Called with the reason key instead of `onSelect`, for an unavailable segment. */
  onUnavailable?: (reasonKey: string) => void;
  t: Translate;
  /** Accessible group name. A bare row of buttons has no name at all. */
  label: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex rounded-control border border-control-edge"
    >
      {segments.map((segment) => {
        const unavailable = segment.reasonKey !== undefined;
        const active = segment.value === value;
        const className = segmentClass(active, unavailable);
        const title = unavailable ? t(segment.reasonKey as string) : undefined;
        if (hrefFor !== undefined) {
          return (
            <Link
              key={segment.value}
              href={hrefFor(segment.value)}
              // `aria-current` rather than `aria-pressed`: a link is not a toggle, and a
              // screen reader announces the two differently. The visual fill is the same.
              aria-current={active ? "true" : undefined}
              title={title}
              className={className}
            >
              {t(segment.labelKey)}
            </Link>
          );
        }
        if (submitName !== undefined) {
          return (
            <button
              key={segment.value}
              type="submit"
              name={submitName}
              value={segment.value}
              // `aria-pressed` rather than `aria-current`: this is the state, and
              // pressing another segment changes it. A submit button that is already
              // the current value stays operable -- the backend answers `unchanged`,
              // which is a real outcome and not an error.
              aria-pressed={active}
              title={title}
              className={className}
            >
              {t(segment.labelKey)}
            </button>
          );
        }
        return (
          <button
            key={segment.value}
            type="button"
            aria-pressed={active}
            // Not `aria-disabled`: it is genuinely operable and genuinely answers.
            title={title}
            onClick={() =>
              unavailable
                ? onUnavailable?.(segment.reasonKey as string)
                : onSelect?.(segment.value)
            }
            className={className}
          >
            {t(segment.labelKey)}
          </button>
        );
      })}
    </div>
  );
}
