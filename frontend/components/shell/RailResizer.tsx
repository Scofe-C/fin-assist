"use client";

import { useCallback, useRef, useState } from "react";

import { setRailWidth } from "../../app/actions";
import { clampRailWidth } from "../../lib/rail-width";

/**
 * Drag the chat rail wider or narrower, and remember it.
 *
 * The first drag interaction in this codebase, and it follows `AutoRefresh`'s shape rather
 * than inventing one: the island reads the pointer and owns nothing else. The bounds and
 * the rounding are `lib/rail-width.clampRailWidth`, because `vitest.config.ts` is node-only
 * and a clamp written inside this component is a clamp with no possible test. The constants
 * arrive as props from `AppShell`, which imports them from `lib/` -- a server component
 * importing a non-component value from a `"use client"` module gets a client *reference*
 * rather than the value, which `board.ts` records the cost of.
 *
 * ## Three things happen, and only one of them is a round trip
 *
 * The pointer sets `--rail-w` on `<html>` directly, so the rail tracks the cursor with no
 * React render and no server involved. The commit is one `setRailWidth` on pointer-up, not
 * one per move: a server action per pointermove would be a write and a `revalidatePath` at
 * sixty hertz. And the *stored* width is only ever read on the server, so a reload renders
 * the rail at its remembered width in the first paint -- there is no width in client state
 * that could disagree with the markup.
 *
 * ## It is a control before it is a drag
 *
 * `role="separator"` with `aria-valuenow` and arrow keys, because a resize handle that only
 * answers to a pointer cannot be reached at all without one. That is the same refusal this
 * page makes elsewhere for a control whose activation cannot succeed -- here the control
 * would exist and simply be unreachable, which is worse than absent because it looks
 * available. Arrow keys commit immediately: a keypress is already a discrete decision,
 * where a drag is a stream of them.
 *
 * The starting width is a **prop**, not a measurement. `aria-valuenow` has to be true in
 * the server-rendered markup, and the two ways to avoid a prop both fail there: measuring
 * the rail in an effect means the first render announces a width it does not have and then
 * corrects itself, and reading the custom property means the same. `AppShell` reads the
 * cookie it already had to read, so the number is right in the first paint. During a drag
 * the element is measured, because by then what is on screen is the truth.
 */
export function RailResizer({
  width,
  min,
  max,
  step,
  label,
}: {
  /** The rail's width as the server rendered it, from the cookie. */
  width: number;
  min: number;
  max: number;
  step: number;
  label: string;
}) {
  const handle = useRef<HTMLDivElement>(null);
  const drag = useRef<{ startX: number; startWidth: number } | null>(null);
  const [current, setCurrent] = useState(width);

  const railWidthNow = useCallback((): number => {
    const rail = handle.current?.closest("aside");
    return rail === null || rail === undefined ? width : rail.getBoundingClientRect().width;
  }, [width]);

  const apply = useCallback((next: number): number => {
    const clamped = clampRailWidth(next);
    document.documentElement.style.setProperty("--rail-w", `${clamped}px`);
    setCurrent(clamped);
    return clamped;
  }, []);

  const onPointerDown = (event: React.PointerEvent<HTMLDivElement>): void => {
    // Only the primary button, and capture on this element: without capture a fast drag
    // leaves the 6px handle and the rail stops following the cursor half way across.
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { startX: event.clientX, startWidth: railWidthNow() };
  };

  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>): void => {
    const from = drag.current;
    if (from === null) return;
    // The rail is on the right, so leftward is wider. Getting this backwards is the one
    // sign error here that a test cannot see, because the arithmetic is correct either way.
    apply(from.startWidth + (from.startX - event.clientX));
  };

  const onPointerUp = (event: React.PointerEvent<HTMLDivElement>): void => {
    if (drag.current === null) return;
    drag.current = null;
    event.currentTarget.releasePointerCapture(event.pointerId);
    void setRailWidth(clampRailWidth(railWidthNow()));
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>): void => {
    const by = event.key === "ArrowLeft" ? step : event.key === "ArrowRight" ? -step : 0;
    if (by === 0) return;
    event.preventDefault();
    void setRailWidth(apply(railWidthNow() + by));
  };

  return (
    <div
      ref={handle}
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={current}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onKeyDown={onKeyDown}
      // Its own hit area is wider than the line it draws: a 1px border is not a target a
      // pointer can find. `--control-edge` and not `--border`, the rule for anything a
      // reader can press.
      className={
        "absolute inset-y-0 -left-1 z-10 w-2 cursor-col-resize touch-none " +
        "hover:bg-control-edge focus-visible:outline-2 focus-visible:outline-offset-0 " +
        "focus-visible:outline-fg-interactive"
      }
    />
  );
}
