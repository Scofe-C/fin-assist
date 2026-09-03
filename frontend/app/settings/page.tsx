import { AppShell } from "../../components/shell/AppShell";
import { ChatRail } from "../../components/shell/ChatRail";
import { ScopeSwitcher } from "../../components/shell/ScopeSwitcher";
import { PreferenceCard } from "../../components/settings/PreferenceCard";
import { ProposalCard } from "../../components/settings/ProposalCard";
import { Panel } from "../../components/ui/Panel";
import { scopeFromParam } from "../../lib/board";
import type { Account } from "../../lib/board";
import { translator } from "../../lib/i18n";
import { currentLocale } from "../../lib/locale";
import { collapsedPanels } from "../../lib/panels-server";
import { fetchJson } from "../../lib/server/api";
import { decidedFrom, decisionOutcomeKey, orphanOutcome } from "../../lib/proposals-view";
import { markProposalSeen, markSeen, readPreferences } from "../../lib/server/preferences";
import { savedEmailFrom } from "../../lib/contact-view";
import { readContact } from "../../lib/server/user";
import { ContactCard } from "../../components/settings/ContactCard";
import { savedFrom } from "../../lib/settings-view";

/**
 * `/settings` -- `docs/blocks-frontend/page-settings.md`.
 *
 * The sixth page of `docs/blocks/06-frontend.md`'s list, and the one that section
 * calls non-optional. The reason it gives is the whole design: `seen_at` needs a
 * real viewing to drive it, so two of Block 02 section 8's five prompt tiers have no
 * producer until a surface shows somebody a value.
 *
 * ## The read comes first, and the seen-write follows the render
 *
 * `markSeen` is issued **after** `readPreferences`, so a first visit displays
 * `default_unseen` for every default. That is the honest ordering: what this page
 * shows is what a chat turn opened at that instant would have been told, because both
 * are built from the same read through the same `tier_of`. Marking first would make
 * the page assert a tier no turn in this system's history had ever had -- and would
 * make the forbidden tier unobservable on the one surface whose job is to show it.
 *
 * Its failure is ignored, deliberately and only here. A preference displayed but not
 * recorded as displayed stays in the forbidden tier, so the assistant keeps declining
 * to cite it. That is the cautious direction; refusing to render the page because a
 * timestamp could not be written is the opposite trade.
 *
 * ## The proposal cards sit above the five, and rendering one marks it
 *
 * Block 07 section 3.3 puts them at the top of this page and at the end of a report --
 * two positions for one record, so `ProposalCard` is shared rather than reimplemented.
 * A card is a question about something the assistant believes it heard, and it goes
 * above the settings it would change because it is the only thing on this page that is
 * waiting on the reader.
 *
 * `markProposalSeen` follows the render for the same reason `markSeen` does, and it
 * matters more here: for a proposal, being seen *is* being rendered, and it starts the
 * thirty-day clock that is the only thing that ever releases the `pref_key` an
 * unanswered proposal is holding.
 *
 * ## Zero client JavaScript
 *
 * Like `/`, `/holdings` and `/reports`. Nothing here is live and nothing counts down,
 * so every control is a `<form>` posting to a server action.
 *
 * ## `?account=` is carried and does not filter
 *
 * The same as `/alerts` and `/reports`. A preference belongs to a user, not to an
 * account; filtering here would invent a dimension `user_preference` does not have.
 * The scope still travels so that moving between pages keeps it.
 *
 * `force-dynamic` because `next build` runs with no API reachable.
 */
export const dynamic = "force-dynamic";

export default async function Settings({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const locale = await currentLocale();
  const t = translator(locale);
  const collapsed = await collapsedPanels();
  const params = await searchParams;

  const accountsResult = await fetchJson<Account[]>("/v1/accounts");
  const accounts = accountsResult.ok ? accountsResult.data : [];
  const scope = scopeFromParam(params.account, accounts);
  const saved = savedFrom(params);
  const decided = decidedFrom(params);

  const result = await readPreferences();
  // A second read, and its failure is independent of the preferences read's. They come
  // from two endpoints over two tables, and a page that hid the address because the
  // preference read failed would be reporting a fault in the wrong subsystem.
  const contact = await readContact();
  const emailOutcome = savedEmailFrom(params);

  const switcher = (
    <ScopeSwitcher accounts={accounts} current={scope} t={t} basePath="/settings" />
  );
  const shell = (content: React.ReactNode) => (
    <AppShell
      accounts={accounts}
      scope={scope}
      active="settings"
      collapsed={collapsed}
      chat={<ChatRail scope={scope} accounts={accounts} locale={locale} />}
      t={t}
    >
      {content}
    </AppShell>
  );

  if (!result.ok) {
    // An unreachable API is not "you have no preferences", and on this page the
    // difference matters more than elsewhere: an empty settings page reads as a
    // feature that does not exist, and the reader would go looking for it.
    return shell(
      <Panel title={t("settings.title")} meta={switcher}>
        <p className="text-fg text-sm">{t("common.unreachable")}</p>
        <p className="mono text-fg-subtle mt-1 text-xs">
          {result.status === 0 ? result.detail : `${result.status} ${result.detail}`}
        </p>
      </Panel>
    );
  }

  const { preferences, missing, proposals } = result.data;
  // After the render decision above and before the return, which is the ordering the
  // docstring argues for -- `preferences` is already fixed, so nothing below moves.
  await markSeen(preferences.map((pref) => pref.key));
  // One request per card rather than a batch, because the route is id-addressed and
  // the id is what a card is: a batch endpoint would have to take a list of ids, and
  // the only caller that could build one is this loop.
  for (const proposal of proposals) await markProposalSeen(proposal.id);
  const orphaned = orphanOutcome(
    decided,
    proposals,
    preferences.map((pref) => pref.key),
  );

  return shell(
    <Panel title={t("settings.title")} meta={switcher}>
      <p className="text-fg-muted mb-4 max-w-prose text-sm">{t("settings.intro")}</p>

      {/*
        Above the preference cards and outside their list, because it is not one of them:
        the five carry a tier and this carries none. First because it is the one setting
        on this page with a consequence a reader can miss -- every alert and report mail
        has been going to migration 012's seed address, and until now there was nowhere
        to see that, let alone change it.
      */}
      <div className="mb-4 flex max-w-prose flex-col gap-3">
        <ContactCard
          contact={contact.ok ? contact.data : null}
          outcome={emailOutcome}
          accountId={scope}
          t={t}
        />
      </div>

      {/*
        One banner rather than a card per absent key. A key with no row is a fact
        about the system -- the startup step never reached this user -- and not a
        preference whose value is a fallback. Rendering it as a sixth tier would put
        a claim about provenance on something that has none.
      */}
      {missing.length === 0 ? null : (
        <p className="text-fg mb-4 max-w-prose text-sm" role="status">
          {t("settings.missing", { keys: missing.join(", "), n: missing.length })}
        </p>
      )}

      {/*
        The answer to a decision whose card has gone, which is every successful one:
        both answers resolve the proposal, so the card the sentence belongs to is not
        in the next render. Declining otherwise changes nothing a reader can see.
      */}
      {orphaned === null ? null : (
        <p className="text-fg mb-4 max-w-prose text-sm" role="status">
          {t(decisionOutcomeKey(orphaned))}
        </p>
      )}

      {proposals.length === 0 ? null : (
        <div className="mb-4 flex max-w-prose flex-col gap-3">
          {proposals.map((proposal) => (
            <ProposalCard
              key={proposal.id}
              proposal={proposal}
              decided={decided}
              accountId={scope}
              t={t}
            />
          ))}
        </div>
      )}

      <div className="flex max-w-prose flex-col gap-3">
        {preferences.map((pref) => (
          <PreferenceCard
            key={pref.key}
            pref={pref}
            saved={saved}
            accountId={scope}
            t={t}
          />
        ))}
      </div>
    </Panel>
  );
}
