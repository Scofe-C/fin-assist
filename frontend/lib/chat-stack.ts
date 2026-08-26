/**
 * The card stack: a session's questions and answers as independent units, and the
 * shape they are stored in.
 *
 * `docs/blocks-frontend/page-ask.md` section "Runs" asks for cards that "stack as
 * independent question-and-answer units, each carrying an id, a timestamp, and the
 * account scope it ran against", and says the list endpoint does not exist yet: "in
 * v1 keep the stack for the session and structure the card exactly as the persisted
 * form, so v2 is a data source change and not a component change".
 *
 * ## Why this is a unit rather than an array in the component
 *
 * Until now `ChatClient` rendered one `AnswerPanel` and threw the previous answer
 * away, while the backend has remembered the whole thread since Unit 45. That is a
 * memory the reader cannot see: the model answers "and what did I pay for it?" from a
 * question no longer on screen. The thread id was deliberately kept in React state and
 * out of `sessionStorage` for exactly that reason -- a thread that survived a reload
 * with nothing rendered would be worse, not better. The stack is what makes persisting
 * it honest, so the two are stored together, in one blob, written and read as one
 * value. A stack without its thread would continue a conversation the cards do not
 * show; a thread without its stack is the invisible memory again.
 *
 * ## The shape is the persisted form, and it has no scope field
 *
 * The spec asks the card to carry "the account scope it ran against". It does not, and
 * the deviation is deliberate on two independent grounds:
 *
 * - **Nothing scopes a turn.** `POST /v1/chat` carries no account, and the tools that
 *   read holdings declare no arguments at all. `ChatRail`'s docstring records the same
 *   thing and `ChatHeader` prints the qualification -- "viewing X" *and* "answers
 *   cover every account". A per-card scope line would claim a scoping that does not
 *   happen, once per card.
 * - **The persisted form has no source for it.** `conversation`, `message` and
 *   `agent_run` carry no account column (migration 007). A field that would be null in
 *   every row a list endpoint could ever return is not the persisted form; it is a
 *   guess about a future one.
 *
 * The rest of the card is one-to-one with what a list endpoint would return:
 * `question` and `asked_at` are a `message` row (`role='user'`, `content`,
 * `created_at`), `conversation_id` and `run_id` are the two foreign keys, and `answer`
 * is exactly what `GET /v1/chat/runs/{id}` already serves. `card_id` is the one
 * client-only field, and it exists because React needs a stable key before the server
 * has given the turn any id at all.
 *
 * Cost per run is also asked for "only when Settings -> cost visibility is on". There
 * is no such preference -- `domain/preferences.PREF_KEYS` is five keys and none of
 * them is this -- and `AnswerPanel`'s footer already prints cost unconditionally. So
 * the card shows what the footer shows, and inventing a sixth preference to gate it
 * was not this unit's work.
 *
 * ## Pure, and here rather than in the component
 *
 * `vitest.config.ts` is node-only, so a decision written as JSX is a decision no test
 * can reach -- the Unit 12 lesson. Every rule about what a card is, when one is
 * dropped, which one is recoverable and what a stored blob is allowed to be lives
 * here; `ChatClient` owns the clock, the ids and the network, and calls these.
 */

import type { components } from "./api-types";

export type ChatAnswer = components["schemas"]["ChatAnswerOut"];

/** The `sessionStorage` key. One key: the stack and its thread travel together. */
export const STACK_KEY = "fin-assist.chat.stack";

/**
 * The stored shape's version, refused rather than migrated on mismatch.
 *
 * Same posture as `evals/cases.py` refusing an unknown assertion key: a blob written
 * by another build is read by guessing at its fields or not at all, and guessing puts
 * a half-understood answer on screen with a run id under it. Dropping it costs a
 * session's scrollback and nothing else -- the runs themselves are in Postgres.
 */
export const STACK_VERSION = 1;

/**
 * How many cards a session keeps.
 *
 * Deliberately the same number as `domain/threads.MAX_TURNS`, and deliberately not
 * derived from it: they are two different quantities that happen to agree. The thread
 * cap is what the backend will still answer; this is what a browser will hold, and a
 * stack outlives any single thread -- a refusal starts a new one and the older cards
 * stay. If either moves, the other does not have to.
 */
export const MAX_CARDS = 20;

/**
 * One question and its answer.
 *
 * `run_id` and `conversation_id` are strings for the reason `ChatClient` keeps them as
 * strings: they only ever go into a URL, a request body or on screen, and parsing them
 * would reach around the money rules for nothing.
 */
export type Card = {
  /** Client-generated. The server has no id for a turn until the first progress event. */
  card_id: string;
  question: string;
  /** ISO 8601, as `message.created_at` would arrive. */
  asked_at: string;
  conversation_id: string | null;
  run_id: string | null;
  /** `null` until the turn settles, which is not the same as an answer with no text. */
  answer: ChatAnswer | null;
  /** Settled while nobody was watching -- true only on the recover-on-mount path. */
  away: boolean;
};

export type Stack = {
  version: number;
  /** The thread the next question continues, or `null` to start one. */
  thread_id: string | null;
  cards: Card[];
};

export function emptyStack(): Stack {
  return { version: STACK_VERSION, thread_id: null, cards: [] };
}

/**
 * What a card is, which is three answers and not two.
 *
 * A card with no answer is not automatically a turn still running. Read back from
 * storage after a reload it may be one whose run id never arrived -- the stream broke
 * before the first progress event -- and that turn is genuinely unreadable: there is no
 * endpoint that lists runs. It is still shown, and shown as `orphaned` rather than as a
 * spinner that never stops or as a card silently deleted. A run that reached the model
 * was paid for, so removing its card would hide a charge, which is missing-is-not-zero
 * applied to the stack.
 */
export type CardState = "settled" | "pending" | "orphaned";

export function cardState(card: Card): CardState {
  if (card.answer !== null) return "settled";
  return card.run_id === null ? "orphaned" : "pending";
}

/**
 * The one sentence under a card's body, or none.
 *
 * `cardState` answers what a card *is*; this answers what to say about it, and the two
 * are not the same function because the answer depends on what else is on screen. Found
 * by driving the real page: a stack restored from storage with a turn still in flight
 * put that card into recovery, which made it the active card, which suppressed the
 * sentence -- and the progress trail it was suppressed in favour of renders nothing
 * when it has no events. So a card being polled for up to a minute said nothing at all,
 * which is the "spinner that is not even a spinner" version of the state this whole
 * module exists to keep distinct.
 *
 * The order of the branches is the rule:
 *
 * 1. an answer speaks for itself
 * 2. a moving trail speaks for the card, so a second sentence beside it is noise
 * 3. a run id and no trail is a turn being read back by id -- say so
 * 4. no run id but this client just posted it: the send button already reads "Asking",
 *    and calling it orphaned for the second before the first event arrives would be a
 *    refusal that undoes itself
 * 5. otherwise there is no id and nobody is driving it, which is unrecoverable
 *
 * Four and five are the pair worth naming: they are the same card, and what separates
 * them is whether this page is the one that asked.
 */
export type CardStatus = "none" | "running" | "orphaned";

export function cardStatus(
  card: Card,
  view: { active: boolean; hasTrail: boolean },
): CardStatus {
  if (card.answer !== null) return "none";
  if (view.hasTrail) return "none";
  if (card.run_id !== null) return "running";
  return view.active ? "none" : "orphaned";
}

/** Append a question, oldest cards falling off the end. */
export function openCard(
  stack: Stack,
  card: { card_id: string; question: string; asked_at: string },
): Stack {
  const opened: Card = {
    card_id: card.card_id,
    question: card.question,
    asked_at: card.asked_at,
    conversation_id: null,
    run_id: null,
    answer: null,
    away: false,
  };
  return { ...stack, cards: [...stack.cards, opened].slice(-MAX_CARDS) };
}

/**
 * Remove a card whose turn never started.
 *
 * The four refusals -- busy, thread ended, thread gone, API unreachable -- all return
 * before the stream opens, so no run exists and none ever will. Without this the stack
 * grows a card that can never settle and can never be recovered, which is the one thing
 * worse than not showing the question at all.
 */
export function dropCard(stack: Stack, cardId: string): Stack {
  return { ...stack, cards: stack.cards.filter((card) => card.card_id !== cardId) };
}

/**
 * Record the ids as the stream reveals them.
 *
 * Both are set unconditionally rather than only when currently null: on turn one this
 * is how the thread is learned at all, and on later turns it is the same value again.
 * The thread is written to the stack as well as to the card, because the stack's copy
 * is what the *next* question continues while the card's is what says which
 * conversation this answer belonged to.
 */
export function noteIds(
  stack: Stack,
  cardId: string,
  ids: { run_id?: string; conversation_id?: string },
): Stack {
  const cards = stack.cards.map((card) =>
    card.card_id === cardId
      ? {
          ...card,
          run_id: ids.run_id ?? card.run_id,
          conversation_id: ids.conversation_id ?? card.conversation_id,
        }
      : card,
  );
  return { ...stack, thread_id: ids.conversation_id ?? stack.thread_id, cards };
}

/**
 * Settle a card.
 *
 * `away` is the caller's to decide and is not inferred from anything here, because the
 * two callers of the recovery loop are indistinguishable from inside it: a reload lands
 * on a run that finished while the reader was gone, and a dropped stream lands on one
 * that finished while they watched a progress trail. Only the first is "completed while
 * you were away".
 */
export function settleCard(
  stack: Stack,
  cardId: string,
  answer: ChatAnswer,
  away = false,
): Stack {
  const cards = stack.cards.map((card) =>
    card.card_id === cardId ? { ...card, answer, away } : card,
  );
  return { ...stack, cards };
}

/** Forget the thread but keep the cards: the next question starts a new conversation. */
export function endThread(stack: Stack): Stack {
  return { ...stack, thread_id: null };
}

/**
 * The card to read back on mount, if there is one.
 *
 * The newest pending card and not the first, because only one turn runs at a time -- an
 * older pending card is one the reader navigated away from before this build could
 * recover it, and re-polling it would spend a minute on a run whose successor has
 * already been asked.
 */
export function pendingCard(stack: Stack): Card | null {
  for (let index = stack.cards.length - 1; index >= 0; index -= 1) {
    const card = stack.cards[index];
    if (card !== undefined && cardState(card) === "pending") return card;
  }
  return null;
}

/**
 * Which cards begin a conversation the card before them was not part of.
 *
 * The stack outlives a thread: a refusal -- the twentieth turn, a build that moved
 * under it, a thread that is gone -- drops the id and the next question opens a new
 * conversation, while the older cards stay on screen. Nothing on the card itself says
 * so, and the difference matters to the reader in the one way this whole unit is
 * about: the model can see the turns above a boundary only if they are on its side of
 * it, so "and what did I pay for it?" is answerable above the line and is a question
 * about nothing below it.
 *
 * A `null` id claims nothing. An orphaned card never learned which conversation it
 * belonged to, so it is skipped rather than treated as a boundary in both directions
 * -- comparing against it would report two breaks where there was none.
 */
export function threadBreaks(cards: readonly Card[]): Set<string> {
  const breaks = new Set<string>();
  let previous: string | null = null;
  for (const card of cards) {
    if (card.conversation_id === null) continue;
    if (previous !== null && previous !== card.conversation_id) breaks.add(card.card_id);
    previous = card.conversation_id;
  }
  return breaks;
}

/**
 * A stored blob, or an empty stack.
 *
 * Everything unrecognised reads as empty: a wrong version, a parse failure, a missing
 * field, a card that is not an object. This is a browser-owned string that a reader can
 * edit by hand and that a previous build wrote under different rules, so the only safe
 * posture is to accept the shape this build writes and nothing else.
 */
export function readStack(raw: string | null): Stack {
  if (raw === null) return emptyStack();
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return emptyStack();
  }
  if (!isRecord(parsed) || parsed.version !== STACK_VERSION) return emptyStack();
  if (!Array.isArray(parsed.cards)) return emptyStack();
  const cards: Card[] = [];
  for (const item of parsed.cards) {
    const card = asCard(item);
    if (card === null) return emptyStack();
    cards.push(card);
  }
  return {
    version: STACK_VERSION,
    thread_id: typeof parsed.thread_id === "string" ? parsed.thread_id : null,
    cards: cards.slice(-MAX_CARDS),
  };
}

export function writeStack(stack: Stack): string {
  return JSON.stringify({ ...stack, version: STACK_VERSION });
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function asCard(value: unknown): Card | null {
  if (!isRecord(value)) return null;
  const { card_id, question, asked_at, conversation_id, run_id, answer, away } = value;
  if (typeof card_id !== "string" || typeof question !== "string") return null;
  if (typeof asked_at !== "string") return null;
  if (conversation_id !== null && conversation_id !== undefined) {
    if (typeof conversation_id !== "string") return null;
  }
  if (run_id !== null && run_id !== undefined && typeof run_id !== "string") return null;
  // The answer is `ChatAnswerOut` as the API served it and is not re-validated field by
  // field: it is a shape this build did not invent, `AnswerPanel` already renders every
  // status it declares, and a partial check here would be a second, weaker copy of the
  // OpenAPI contract. What is checked is that it is an object or absent, which is what
  // separates the three card states.
  if (answer !== null && answer !== undefined && !isRecord(answer)) return null;
  return {
    card_id,
    question,
    asked_at,
    conversation_id: typeof conversation_id === "string" ? conversation_id : null,
    run_id: typeof run_id === "string" ? run_id : null,
    answer: isRecord(answer) ? (answer as ChatAnswer) : null,
    away: away === true,
  };
}

/**
 * The time a question was asked, as a clock reading.
 *
 * An absolute time rather than an age, which is the opposite of what every other
 * freshness display in this product does -- and for a reason that does not apply to
 * those. An `as_of` answers "how old is this figure", where the distance is the whole
 * point and a stale one misleads. A card is a log entry: it answers "when did I ask
 * this", the distance is not the point, and an age printed into a stack that only
 * re-renders when a new turn starts would sit there saying "2m ago" an hour later.
 * Nothing in the stack ticks, so nothing in it may depend on the current time.
 *
 * The 24-hour cycle is asked for explicitly, and that is the part with a consequence:
 * without it this locale pair disagrees about the same instant -- `en` renders midnight
 * as "12:05 AM" and `zh` as "00:05" -- so the clock on a card would change shape with
 * the language. `hourCycle: "h23"` rather than `hour12: false` because `h23` is the one
 * that names 00 rather than 24 as the first hour; on this Node the two are
 * indistinguishable, measured rather than assumed, and the test does not claim a
 * difference it cannot see.
 *
 * The time zone is a parameter so a test can pin it -- otherwise the assertion is about
 * the box it runs on. Both locales format to the same ASCII digits and colon, which is
 * what keeps this out of the message catalogues: it is a number, not a sentence.
 *
 * An unparseable stamp answers `null` and the caller prints nothing, rather than
 * "Invalid Date" -- the one rendering that would make a stored blob's damage look like
 * a claim about the turn. The check is `format` throwing rather than `Number.isNaN`,
 * because `Number` is a restricted global outside `lib/money.ts` and reaching for it
 * here would be dodging the rule rather than the reasoning behind it.
 */
export function clockLabel(iso: string, locale: string, timeZone?: string): string | null {
  try {
    return new Intl.DateTimeFormat(locale, {
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
      timeZone,
    }).format(new Date(iso));
  } catch {
    return null;
  }
}
