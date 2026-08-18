import "server-only";

import { cookies } from "next/headers";

import { type Panel, isCollapsed, panelCookie } from "./panels";

/**
 * Whether each rail is collapsed, read from the cookies on the server.
 *
 * Split from `panels.ts` so the state machine stays testable: `vitest.config.ts` is
 * node-only and `next/headers` cannot be imported there. Same split as `theme.ts` against
 * `prefs.ts`.
 *
 * Read in `AppShell` rather than in the layout, because the layout renders the toggles and
 * the shell renders what they toggle -- and only one of the two can read `searchParams`.
 */
export async function collapsedPanels(): Promise<Record<Panel, boolean>> {
  const store = await cookies();
  const read = (panel: Panel) => isCollapsed(store.get(panelCookie(panel))?.value);
  return { rail: read("rail"), chat: read("chat") };
}
