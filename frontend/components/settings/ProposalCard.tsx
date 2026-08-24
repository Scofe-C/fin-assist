import { decideProposalAction } from "../../app/actions";
import type { Translate } from "../../lib/i18n";
import {
  addedItems,
  decidedIs,
  decisionOutcomeKey,
  isAddition,
  strengthKey,
  valueText,
} from "../../lib/proposals-view";
import type { Decided, Proposal } from "../../lib/proposals-view";
import { choiceKey, labelKey } from "../../lib/settings-view";
import { buttonClass } from "../primitives/Button";
import { Card } from "../primitives/Card";

/**
 * One preference the assistant believes it heard, and the two answers to it.
 *
 * Block 07 section 3.3, and the one component in this frontend rendered on two
 * unrelated pages: the top of `/settings` and the end of a report. That is the design
 * saying they are **two positions for one record**, so a second rendering would be two
 * places for the same card to disagree -- the argument `ReportBody` is shared with the
 * printable view under.
 *
 * ## The quote is the card
 *
 * Everything else here is a consequence of it. `evidence_quote` is the user's own
 * sentence, checked verbatim against their own message before the row was written, and
 * the reason the card can be believed at all. A card that paraphrased what it heard
 * would be asking somebody to confirm the assistant's reading of them, which is the
 * failure the whole proposal path exists to avoid.
 *
 * ## Two controls, and a sentence where the third would be
 *
 * Section 3.3 draws three: remember it, no, later. "Later" writes nothing -- the card
 * reshows next time and the daily expiry is the release valve -- so a third button
 * would be a control whose activation does nothing, which `ARCHITECTURE.md` section 8
 * says cannot be told from a broken one. The sentence under the buttons is that third
 * answer, stated rather than dressed as a control. Block 07 section 4 records the
 * override with the original line kept.
 *
 * ## No hue, no client JavaScript, and no `primary`
 *
 * A preference has no direction of money, so nothing here is coloured. Both answers are
 * `secondary`, which looks like the weaker choice and is the right one: the brief allows
 * **at most one `primary` per view**, and `/settings` can hold a card per `pref_key`.
 * Giving the affirmative answer the emphatic variant would break that rule the first
 * time two proposals were pending -- and on a card asking somebody to confirm what a
 * model believes it heard, the emphatic variant is arguing for one of the answers.
 *
 * Both controls are plain `<form>` submissions, which keeps `/settings` and
 * `/reports/[id]` at zero client JavaScript -- the property both pages are built on.
 */
export function ProposalCard({
  proposal,
  decided,
  accountId,
  reportId,
  t,
}: {
  proposal: Proposal;
  decided: Decided | null;
  accountId: number | null;
  reportId?: string;
  t: Translate;
}) {
  const outcome =
    decided !== null && decidedIs(decided, proposal.id) ? decided.outcome : null;
  const label = t(labelKey(proposal.key));
  // An addition names what it adds, not the list it would produce. `value` is the
  // merged list, so printing it after "add" says "add Defense, tobacco, coal" when
  // two of the three are already stored -- true of the write and false as a sentence.
  const added = addedItems(proposal);
  const adding = isAddition(proposal) && added.length > 0;
  // A closed vocabulary is stored as a token and read as a label. Without this the
  // card said "set your horizon to short_term" -- the stored value, at a reader, in
  // the one language this product is not written in. `choices` travels on the wire
  // precisely so the decision is not copied here.
  const raw = adding ? added.join(", ") : valueText(proposal.value);
  const shown =
    typeof proposal.value === "string" && proposal.choices.includes(proposal.value)
      ? t(choiceKey(proposal.key, proposal.value))
      : raw;

  const button = (answer: "accept" | "decline", key: string) => (
    <form action={decideProposalAction}>
      <input type="hidden" name="id" value={String(proposal.id)} />
      <input type="hidden" name="answer" value={answer} />
      {/* Where to send the reader back. A token and an id, never a path: the action
          rebuilds the URL, because a redirect target read out of a form field is an
          open redirect however careful this component is. */}
      <input type="hidden" name="surface" value={reportId === undefined ? "settings" : "report"} />
      {reportId === undefined ? null : (
        <input type="hidden" name="report" value={reportId} />
      )}
      {accountId === null ? null : (
        <input type="hidden" name="account" value={String(accountId)} />
      )}
      <button type="submit" className={buttonClass("secondary")}>
        {t(key)}
      </button>
    </form>
  );

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="text-fg text-sm font-medium">{t("proposals.heading")}</h2>
        <p className="text-fg-muted text-sm">{t(strengthKey(proposal.strength))}</p>
      </div>

      {/* The user's own words. Quoted rather than restated, which is what the row
          stores and what makes the tier above `chat_inferred` mean anything. */}
      {proposal.quote === null ? null : (
        <blockquote className="border-border text-fg border-l-2 pl-2 text-sm">
          {proposal.quote}
        </blockquote>
      )}

      {/*
        What would change, in the two shapes it can take. An append leaves what is
        there alone; a replacement does not, and a reader approving the wrong one of
        those has been misled by the sentence rather than by the write.
      */}
      <p className="text-fg text-sm">
        {adding
          ? t("proposals.add", { value: shown, key: label })
          : t("proposals.set", { value: shown, key: label })}
      </p>

      <div className="flex flex-wrap items-center gap-2">
        {button("accept", "proposals.accept")}
        {button("decline", "proposals.decline")}
      </div>

      {/* Section 3.3's third control, as the sentence it actually is. */}
      <p className="text-fg-subtle text-[11px]">{t("proposals.later")}</p>

      {outcome === null ? null : (
        <p className="text-fg-muted text-[11px]" role="status">
          {t(decisionOutcomeKey(outcome))}
        </p>
      )}
    </Card>
  );
}
