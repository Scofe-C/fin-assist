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
      <div className="space-y-3">
        <ChatHeader mode="expanded" scope={scope} accounts={accounts} t={t} />
        <ChatClient messages={catalogue(locale)} locale={locale} />
      </div>
    </AppShell>
  );
}
