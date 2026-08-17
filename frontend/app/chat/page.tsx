import { ChatClient } from "../../components/chat/ChatClient";
import { catalogue } from "../../lib/i18n";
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

export default async function ChatPage() {
  const locale = await currentLocale();
  return <ChatClient messages={catalogue(locale)} />;
}
