import { ChatClient } from "../../components/chat/ChatClient";
import { AppShell } from "../../components/shell/AppShell";
import { ChatHeader } from "../../components/shell/ChatHeader";
import { type Account, scopeFromParam } from "../../lib/board";
import { catalogue, translator } from "../../lib/i18n";
import { collapsedPanels } from "../../lib/panels-server";
import { fetchJson } from "../../lib/server/api";
import { currentLocale } from "../../lib/locale";

/**
 * A server shell around a client component.
 *
 * The turn has to be driven from the browser -- it posts and then reads a stream --
 * so the interactive part is a client component. What stays on the server is the
 * locale decision and the copy for it, handed over as a prop: the client never
 * reads a cookie and never ships the language it is not rendering.
 *
 * `force-dynamic` because there is nothing here to prerender and `next build` runs
 * with no API reachable. A page that tries to prerender a fetch fails the Docker
 * build rather than the request.
 */
export const dynamic = "force-dynamic";

export default async function ChatPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);

  // The rail's scope switcher needs these, and an accounts read that fails is not fatal:
  // the switcher disappears and the page still works. Failing open is right here for the
  // same reason it is on the board -- the scope is a lens, not the content.
  const collapsed = await collapsedPanels();
  const accountsResult = await fetchJson<Account[]>("/v1/accounts");
  const accounts = accountsResult.ok ? accountsResult.data : [];
  const scope = scopeFromParam((await searchParams).account, accounts);

  // No `ask` slot. This page *is* the panel, and a rail duplicating the page it sits on
  // is chrome pretending to be content -- section 9's "present on every page" is
  // satisfied here by the page rather than by a second copy of it.
  return (
    <AppShell accounts={accounts} scope={scope} active="chat" collapsed={collapsed} t={t}>
      {/* The same header the rail renders, so the control that collapses this back to the
          board occupies the corner the one that expanded it did. `mode` is the only
          difference, which is what makes the two visibly inverse rather than merely both
          present somewhere. */}
      {/* A fixed height, for the reason `ChatRail` gives: the transcript inside scrolls
          only if this box has a height to be shorter than. The figures are `<main>`'s own
          -- 3rem of top bar plus `pt-4`, and `pb-20` below `xl` where the floating Ask
          control reserves its space, `pb-4` above it. This page passes no chat slot, so
          that control is not actually here; the padding is, and a height that ignored it
          would put the composer under the fold by exactly that much.

          `3rem` for the top bar is an approximation, the same one `AppShell` already makes
          in `min-h-[calc(100vh-3rem)]`: the bar is `py-2` around a wrapping flex row, so at
          1440x900 it is 54px and the page overflows by **6px, measured**. That is left
          alone rather than tuned away -- a figure fitted to one viewport is wrong at every
          other one, and the observable cost of these six pixels is six pixels. */}
      <div className="flex h-[calc(100vh-9rem)] flex-col gap-3 xl:h-[calc(100vh-5rem)]">
        <ChatHeader mode="expanded" scope={scope} accounts={accounts} t={t} />
        <ChatClient messages={catalogue(locale)} locale={locale} />
      </div>
    </AppShell>
  );
}
