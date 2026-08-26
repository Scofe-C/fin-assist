"use client";

import { type Card, cardStatus, clockLabel } from "../../lib/chat-stack";
import type { Translate } from "../../lib/i18n";
import { type TurnProgress, ProgressTrail } from "./ProgressTrail";
import { AnswerPanel } from "./AnswerPanel";

/**
 * One question and what became of it.
 *
 * `page-ask.md`: cards stack as **independent question-and-answer units**, and
 * explicitly not as a bubble thread. The distinction is not decoration. A bubble
 * thread implies every turn is in view of every other, and the backend's rule is
 * narrower than that -- a thread ends at `MAX_TURNS`, or when the build moves under
 * it, and the cards from before that boundary stay on screen while the model can no
 * longer see them. A card that carries its own ids and its own timestamp can say
 * where the boundary fell; a chat bubble cannot.
 *
 * ## Three states, and the two that are easy to collapse
 *
 * `cardState` answers `settled`, `pending` or `orphaned`. The collapse worth naming is
 * the last two: both are a card with no answer, and the difference is whether a run id
 * was ever learned. With one the answer is reachable at `GET /v1/chat/runs/{id}` for as
 * long as Postgres holds it; without one there is nothing to read -- no endpoint lists
 * runs. Rendering the second as a spinner would promise an answer that is not coming,
 * and deleting the card would hide a turn that was very likely paid for.
 *
 * What to *say* about a card is `cardStatus` rather than `cardState`, because it also
 * depends on what else is on screen -- a moving progress trail says it better than a
 * sentence would, and a card this page has just posted is not orphaned merely because
 * no id has come back yet. Driving the real page is what found that: a restored stack
 * with a turn in flight rendered a card with an empty body for as long as the polling
 * ran, because the trail it deferred to draws nothing until it has events.
 *
 * ## The question is the card's own copy
 *
 * `ChatAnswerOut` does not carry the question text, so nothing on the wire can restore
 * it. That is why the stack is a stored structure rather than a list of run ids: an
 * answer without its question is a paragraph about an unstated subject, and after a
 * reload it is unreadable.
 */
export function AnswerCard({
  card,
  events,
  active,
  settled,
  newThread,
  locale,
  t,
}: {
  card: Card;
  /** The live turn's progress. Empty for every card that is not the one in flight. */
  events: readonly TurnProgress[];
  active: boolean;
  settled: boolean;
  /** Whether this card opened a conversation the card above it was not part of. */
  newThread: boolean;
  locale: string;
  t: Translate;
}) {
  // The trail renders nothing without events, so whether one is showing -- not whether
  // this card is the active one -- is what decides if a sentence is owed.
  const hasTrail = active && events.length > 0;
  const status = cardStatus(card, { active, hasTrail });
  const asked = clockLabel(card.asked_at, locale);

  return (
    <article className="border-border bg-surface border">
      {newThread ? (
        /* A rule and a sentence, not a hue: this is a fact about what the model can
           see, and colour in this product is the direction of money. */
        <p className="border-border text-fg-subtle border-b px-3 py-1 text-xs">
          {t("chat.card.new_thread")}
        </p>
      ) : null}

      <div className="border-border flex items-baseline justify-between gap-3 border-b px-3 py-1.5">
        <p className="text-fg text-sm">
          <span className="label mr-2">{t("chat.card.question")}</span>
          {card.question}
        </p>
        <p className="label shrink-0 whitespace-nowrap">
          {/* An absent stamp prints nothing rather than a placeholder: the time a
              question was asked is not a figure whose absence a reader must weigh, and
              `MISSING` is reserved for the ones that are. */}
          {asked === null ? null : <span>{asked}</span>}
          {card.run_id === null ? null : (
            <span className="ml-2">
              {t("chat.footer.run")} {card.run_id}
            </span>
          )}
        </p>
      </div>

      <div className="space-y-3 px-3 py-2">
        {/* Only the card in flight has a trail. A settled card's trail would be three
            finished steps saying nothing, once per card, which is how a stack becomes
            a log nobody reads. */}
        {hasTrail ? <ProgressTrail events={events} settled={settled} t={t} /> : null}

        {card.away ? <p className="text-fg-muted text-sm">{t("chat.card.away")}</p> : null}

        {card.answer !== null ? <AnswerPanel answer={card.answer} t={t} /> : null}

        {status === "running" ? (
          <p className="text-fg-muted text-sm">{t("chat.card.running")}</p>
        ) : null}

        {status === "orphaned" ? (
          <p className="text-fg-muted text-sm">{t("chat.unrecoverable")}</p>
        ) : null}
      </div>
    </article>
  );
}
