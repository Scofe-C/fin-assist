/**
 * Whether the transcript is following the conversation, and the one number that decides it.
 *
 * A chat surface scrolls itself, and the rule every reader already knows is conditional:
 * it follows the newest answer **only while you are reading the newest answer**. Scrolling
 * up to re-read an earlier one and being yanked back the moment a progress event lands is
 * worse than never scrolling at all, because the second one you can fix by pressing End.
 *
 * So the decision is "is the box at its bottom right now", asked before the content grows
 * rather than after, and it lives here rather than in the component for the reason
 * `vitest.config.ts` being node-only makes general: a condition written inside JSX is a
 * condition with no possible test.
 */

/**
 * How far from the bottom still counts as the bottom, in CSS pixels.
 *
 * Not zero, and that is the whole reason this is a named number. A browser reports
 * `scrollHeight` and `clientHeight` as fractions under a non-integer device pixel ratio or
 * a browser zoom, so a box scrolled fully down commonly reports a remainder of half a pixel
 * -- an exact comparison then says the reader has scrolled away and the transcript stops
 * following for ever, on some machines and not others.
 *
 * 48 is about one line of prose plus its spacing: far enough to survive that arithmetic and
 * a click on the last row, near enough that deliberately scrolling up by one answer does
 * not still count as being at the bottom.
 */
export const STICK_TOLERANCE_PX = 48;

/** The three numbers of a scrollable element, so the decision needs no DOM. */
export type ScrollBox = {
  scrollTop: number;
  scrollHeight: number;
  clientHeight: number;
};

/**
 * Whether `box` is at its bottom, within the tolerance.
 *
 * A box with nothing to scroll answers **true**, which is the answer that keeps the
 * behaviour right at the start of a conversation: the first question arrives into a box
 * shorter than its container, and a reader who has scrolled nowhere has not scrolled away.
 */
export function atBottom(box: ScrollBox, tolerance: number = STICK_TOLERANCE_PX): boolean {
  return box.scrollHeight - box.scrollTop - box.clientHeight <= tolerance;
}
