import "server-only";

import { cookies } from "next/headers";

import { RAIL_COOKIE, railWidthFrom } from "./rail-width";

/**
 * The chat rail's width for this request, read from the cookie on the server.
 *
 * Split from `rail-width.ts` so the arithmetic stays testable, the same split
 * `panels-server.ts` makes against `panels.ts` and `theme.ts` against `prefs.ts`.
 *
 * Read in `app/layout.tsx` rather than in `AppShell`, which is the opposite of where
 * `collapsedPanels` is read and for a reason worth stating: the layout is the only server
 * component that renders `<html>`, and the width has to reach the first paint as a custom
 * property or the rail renders at 420 and jumps. `AppShell` is rendered by each of seven
 * pages, so putting it there would be seven edits to deliver a value CSS can carry for
 * free.
 */
export async function railWidth(): Promise<number> {
  const store = await cookies();
  return railWidthFrom(store.get(RAIL_COOKIE)?.value);
}
