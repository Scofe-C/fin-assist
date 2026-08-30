"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { shouldRefresh } from "../../lib/board";

/**
 * Re-render the page on an interval, so a figure on screen is not older than the tab.
 *
 * Every page here is `force-dynamic` and correct **at the moment it was rendered**, and
 * nothing had ever re-fetched: a board left open through a session showed the opening
 * price all afternoon, with a freshness label that was itself stale. `as_of` said so
 * honestly, which is the only reason this was a wart rather than a lie.
 *
 * ## The island owns the clock and nothing else
 *
 * ARCHITECTURE section 8 states that rule for a live figure on a page that otherwise
 * ships no client JavaScript, and this is the narrowest possible reading of it: no
 * fetching, no state, no data. `router.refresh()` re-runs the **server** component, so
 * every number is still produced by the same server render as before -- there is no
 * second code path that could compute a figure differently from the first paint, which
 * is what a client-side fetch would have introduced.
 *
 * `/` and `/holdings` shipped zero client JavaScript before this, which was a stated
 * property. It is now "no client JavaScript outside the named islands", which is what
 * ARCHITECTURE's `ui` row already said -- and this is a named one. Decided rather than
 * drifted into: a page whose prices move and never change is worse than a page with
 * three kilobytes of clock on it.
 *
 * ## Two conditions, and both exist because of a real failure mode
 *
 * **Hidden tabs do not refresh.** A dozen forgotten tabs would otherwise poll the API
 * once a minute each, for a reader who is not looking. `visibilitychange` also fires on
 * the way back, which is when a refresh is most wanted -- a tab returned to after an
 * hour is the staleness this component is for -- so returning triggers one immediately
 * rather than waiting out the rest of the interval.
 *
 * **A focused form does not refresh.** `/holdings` and `/alerts` both carry forms, and
 * a re-render underneath somebody typing is the kind of data loss that is impossible to
 * report usefully: they typed, it vanished, and nothing in any log went wrong. React
 * would probably preserve an uncontrolled input's value through a patch, and "probably"
 * is not the standard for somebody's half-entered transaction. The check is the closest
 * form ancestor of the active element, so a reader who is merely reading is unaffected.
 */
export function AutoRefresh({ seconds }: { seconds: number }) {
  const router = useRouter();

  useEffect(() => {
    // The DOM reading is here and the decision is not: `shouldRefresh` is a pure
    // function in `lib/board.ts` with a test, because `vitest.config.ts` is node-only
    // and a condition written inside this component could not have one.
    const tick = (): void => {
      const active = document.activeElement;
      const typing = active instanceof HTMLElement && active.closest("form") !== null;
      if (shouldRefresh({ visible: document.visibilityState === "visible", typing })) {
        router.refresh();
      }
    };

    const timer = window.setInterval(tick, seconds * 1000);
    // On the way back to a tab, not on the way away from it: a reader returning after an
    // hour is exactly the staleness this exists for, and making them wait out the
    // interval would show the stale figure at the one moment they came to look.
    const onVisible = (): void => {
      if (document.visibilityState === "visible") tick();
    };
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [router, seconds]);

  return null;
}
