"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import {
  type Stack,
  STACK_KEY,
  dropCard,
  emptyStack,
  endThread,
  noteIds,
  openCard,
  pendingCard,
  readStack,
  settleCard,
  threadBreaks,
  writeStack,
} from "../../lib/chat-stack";
import { atBottom } from "../../lib/chat-scroll";
import { type Messages, makeTranslate } from "../../lib/i18n";
import { readFrames } from "../../lib/sse";
import { type ChatAnswer } from "./AnswerPanel";
import { CHAT_PRESETS, presetsFor } from "../../lib/chat-stack";
import { buttonClass } from "../primitives/Button";
import { AnswerCard } from "./AnswerCard";
import { type TurnProgress } from "./ProgressTrail";

/**
 * The chat surface: a stack of question-and-answer cards, and the recovery logic that
 * makes a dropped connection cheap.
 *
 * ```
 * idle -> posting -> streaming --answer|error--> the card settles
 *                       |
 *              the stream ends with no terminal frame
 *                       v
 *              recovering: poll the run by id until it settles
 * ```
 *
 * ## The stack, and why the thread is stored with it
 *
 * Unit 45 gave a thread a second turn; until this unit the reader saw one answer at a
 * time, so the model remembered more than the page showed. The thread id was kept in
 * React state and deliberately out of `sessionStorage` for that reason -- a thread
 * that survived a reload with nothing rendered is a memory nobody can see. The card
 * stack is what makes it legible, so the two are now stored as one value under one
 * key: `lib/chat-stack.ts` owns the shape, this owns the clock, the ids and the
 * network.
 *
 * `fin-assist.chat.run_id` is gone with it. The run in flight is the newest card with
 * an id and no answer, which is the same fact the separate key held -- and two places
 * holding one fact is the shape this codebase keeps paying for elsewhere.
 *
 * ## Three things that are not incidental
 *
 * **The run id is stashed the instant it arrives**, onto its card. It comes only in a
 * progress event, and everything downstream -- reload recovery, the busy branch --
 * needs it. A stream that dies before that event is genuinely unrecoverable: there is
 * no endpoint that lists runs, and inventing one would be an audit surface rather than
 * a fix. That card says so rather than spinning for ever or being deleted.
 *
 * **429 is the ordinary case, not a fault.** The API runs one turn at a time, so a
 * second question while the first is going gets refused. Retrying automatically would
 * charge for the same answer twice, so the offer is to read the run already running --
 * and with a stack there is one to point at. There was not before: the old code reset
 * the run id at the top of `ask`, so the button offering to recover it was behind a
 * condition that could never be true.
 *
 * **Nothing is ever re-asked automatically.** Every path out of a broken stream reads
 * by id.
 *
 * ## What a refusal does to the question
 *
 * Four branches return before the stream opens -- busy, thread ended, thread gone, API
 * unreachable. Each drops its card, because a card that can never settle and can never
 * be recovered is worse than no card, and each puts the typed question back in the
 * input. The copy on the thread-ended branch says the next question starts a new
 * conversation, which reads as an instruction to retype it; handing it back is the
 * cheaper half of that promise.
 */

/** What the *input* is doing. What a *turn* is doing lives on its card. */
type Phase = "idle" | "posting" | "streaming" | "recovering" | "busy";

const POLL_INTERVAL_MS = 2000;
// The chat wall-clock budget is 45s, so a minute of polling covers a turn that ran to
// its limit and stopped. Past that, something else is wrong: polling stops and the card
// stays pending, which is true -- the run is still readable by its id.
const POLL_ATTEMPTS = 30;

export function ChatClient({ messages, locale }: { messages: Messages; locale: string }) {
  const t = makeTranslate(messages);

  const [phase, setPhase] = useState<Phase>("idle");
  const [question, setQuestion] = useState("");
  const [events, setEvents] = useState<TurnProgress[]>([]);
  const [detail, setDetail] = useState<string | null>(null);

  // The stack is held twice on purpose and can never disagree: `commit` is the only
  // writer of either, and it writes all three -- the ref, the render state and
  // storage -- in one place. The ref exists because `ask` reads the thread id after
  // several awaits, where component state is whatever it was when the closure was
  // made. Unit 45 solved the same problem with a local; a local cannot work here
  // because the value is also written mid-stream.
  const stackRef = useRef<Stack>(emptyStack());
  const [stack, setStack] = useState<Stack>(emptyStack);
  const commit = useCallback((next: Stack) => {
    stackRef.current = next;
    setStack(next);
    window.sessionStorage.setItem(STACK_KEY, writeStack(next));
  }, []);
  const update = useCallback(
    (change: (current: Stack) => Stack) => commit(change(stackRef.current)),
    [commit],
  );

  /** The card the live progress trail belongs to. */
  const [activeId, setActiveId] = useState<string | null>(null);
  const restored = useRef(false);
  const cardCount = useRef(0);

  // The transcript follows the conversation, and stops following the moment the reader
  // scrolls up. `following` is written by the scroll handler and read by the effect below,
  // so it is a ref rather than state: it changes on every scroll frame and nothing renders
  // differently for it. Making it state would re-render the whole stack while the reader
  // is dragging a scrollbar.
  //
  // It starts true so that the first answer of a fresh conversation scrolls into view.
  const viewport = useRef<HTMLDivElement | null>(null);
  const following = useRef(true);

  // Everything the stack can do is a reason to move: a card appended, an id noted, an
  // answer settled, one more step on the progress trail. Rather than enumerate them, this
  // depends on the stack's identity -- `commit` builds a new object for every one of them,
  // which makes the dependency exactly "something about the turn changed".
  //
  // `scrollTop` is set directly rather than through `scrollIntoView`: the latter walks up
  // and scrolls every scrollable ancestor, which on the rail means scrolling the page as
  // well as the transcript.
  useEffect(() => {
    const box = viewport.current;
    if (box === null || !following.current) return;
    box.scrollTop = box.scrollHeight;
  }, [stack, events.length]);

  const fetchRun = useCallback(async (id: string): Promise<ChatAnswer | null> => {
    const response = await fetch(`/api/chat/runs/${id}`, { cache: "no-store" });
    if (!response.ok) return null;
    return (await response.json()) as ChatAnswer;
  }, []);

  /**
   * Poll one card's run until it settles.
   *
   * `away` is passed in rather than worked out here, because from inside this loop a
   * reload landing on a finished run and a dropped stream landing on one look
   * identical. Only the first is "completed while you were away".
   */
  const recover = useCallback(
    async (cardId: string, runId: string, away: boolean) => {
      setActiveId(cardId);
      setPhase("recovering");
      for (let attempt = 0; attempt < POLL_ATTEMPTS; attempt += 1) {
        const found = await fetchRun(runId);
        if (found !== null && found.status !== "running") {
          update((current) => settleCard(current, cardId, found, away));
          setPhase("idle");
          return;
        }
        await new Promise((resolve) => window.setTimeout(resolve, POLL_INTERVAL_MS));
      }
      // Stop polling, keep the card. It is still pending and that is the honest word
      // for it: the run has an id, so the answer stays readable -- this client has
      // simply stopped asking.
      setActiveId(null);
      setPhase("idle");
      setDetail(null);
    },
    [fetchRun, update],
  );

  // A reload lands here. The stack outlives the page, so a turn that was in flight is
  // still reachable -- which is the entire reason the backend commits the run row
  // before the id leaves the process.
  //
  // Restored in an effect and not in a `useState` initializer: this component is
  // server-rendered first, and a first client render that differs from the server's
  // markup is a hydration error. So the server's empty stack is what hydrates, and the
  // stored one arrives one commit later.
  useEffect(() => {
    if (restored.current) return;
    restored.current = true;
    const stored = readStack(window.sessionStorage.getItem(STACK_KEY));
    if (stored.cards.length === 0 && stored.thread_id === null) return;
    const pending = pendingCard(stored);
    // The state update sits inside the closure rather than in the effect body, which is
    // what `react-hooks/set-state-in-effect` asks for and is also the honest shape: the
    // work this effect starts is the recovery, and the restored stack is the first thing
    // it needs. The read above is synchronous on purpose, so a stack with nothing pending
    // costs one commit and no poll.
    void (async () => {
      commit(stored);
      if (pending === null || pending.run_id === null) return;
      await recover(pending.card_id, pending.run_id, true);
    })();
  }, [commit, recover]);

  async function ask(text: string) {
    const trimmed = text.trim();
    if (trimmed === "" || phase === "posting" || phase === "streaming") return;

    // Not `crypto.randomUUID()`: it is undefined outside a secure context, and the UI
    // is served over plain HTTP on a LAN address. A stamp and a counter are unique for
    // the same reason the stamp alone nearly is -- two questions cannot be asked in one
    // millisecond -- and the counter covers the reload that resets it.
    const askedAt = new Date().toISOString();
    cardCount.current += 1;
    const cardId = `${askedAt}#${cardCount.current}`;

    setPhase("posting");
    setEvents([]);
    setDetail(null);
    setActiveId(cardId);
    update((current) => openCard(current, { card_id: cardId, question: trimmed, asked_at: askedAt }));
    // The card holds the question now, so the input is cleared -- and every refusal
    // below hands it back.
    setQuestion("");

    /** Undo the card and return the question to the reader. */
    const refuse = (message: string) => {
      update((current) => dropCard(current, cardId));
      setActiveId(null);
      setQuestion(trimmed);
      setDetail(message);
    };

    // Read through the ref rather than off `stack`: this closure was made before the
    // card above was appended, and it will read again after several awaits.
    const continuing = stackRef.current.thread_id;

    let response: Response;
    try {
      response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          continuing === null
            ? { question: trimmed }
            : { question: trimmed, conversation_id: continuing },
        ),
      });
    } catch {
      setPhase("idle");
      refuse(t("chat.unavailable"));
      return;
    }

    if (response.status === 429) {
      // `busy` rather than `idle` so the offer to read the turn already running is
      // reachable. The stack is what makes that offer possible at all.
      setPhase("busy");
      refuse(t("chat.busy"));
      return;
    }
    // The thread cannot take another turn: it is full, or the build moved under it, or
    // it is gone. The next question has to start a new one, so the id is dropped
    // **here** rather than left for the reader to work around -- a second press with
    // the same id would get the same refusal, which reads as a broken button.
    //
    // The cards stay. They are what the boundary is drawn between: `threadBreaks` marks
    // the next card as the start of a conversation the ones above are not part of.
    if (response.status === 404 || response.status === 409) {
      update((current) => endThread(current));
      setPhase("idle");
      refuse(t("chat.thread_ended"));
      return;
    }
    if (!response.ok || response.body === null) {
      setPhase("idle");
      refuse(await problemDetail(response, t("chat.unavailable")));
      return;
    }

    setPhase("streaming");
    let terminal = false;
    // The run id this call learns, kept locally as well as on the card: the recovery
    // below runs after the stream, where reading it back off component state would read
    // a value from before the stream started.
    let seen: string | null = null;
    try {
      for await (const frame of readFrames(response.body)) {
        if (frame.event === "progress") {
          const event = JSON.parse(frame.data) as TurnProgress;
          setEvents((current) => [...current, event]);
          const ids: { run_id?: string; conversation_id?: string } = {};
          if (event.kind === "run_started" && event.run_id !== null) {
            seen = String(event.run_id);
            ids.run_id = seen;
          }
          // Off whichever frame carries it rather than a named kind: the thread id is
          // on every frame, so a client reading it off the first one to arrive needs no
          // rule about which kind carries it.
          if (event.conversation_id !== null && event.conversation_id !== undefined) {
            ids.conversation_id = String(event.conversation_id);
          }
          if (ids.run_id !== undefined || ids.conversation_id !== undefined) {
            update((current) => noteIds(current, cardId, ids));
          }
        } else if (frame.event === "answer" || frame.event === "error") {
          terminal = true;
          const answer = JSON.parse(frame.data) as ChatAnswer;
          update((current) => settleCard(current, cardId, answer));
          setPhase("idle");
        }
      }
    } catch {
      // A broken stream, which is not a broken turn.
    }

    if (!terminal) {
      if (seen === null) {
        // Nothing to read back. The card stays and renders as such -- see `cardState`.
        setActiveId(null);
        setPhase("idle");
        setDetail(t("chat.unrecoverable"));
      } else {
        setDetail(t("chat.recovering"));
        await recover(cardId, seen, false);
      }
    }
  }

  // Deliberately different on the server and on the client, which is exactly what
  // `useSyncExternalStore` is for. Randomising in the render body instead produces
  // different HTML on each side -- a hydration mismatch, which React reports as an error
  // and repairs by throwing the server's markup away -- and doing it in an effect is
  // `react-hooks/set-state-in-effect`, which is the same objection one layer up.
  //
  // The server snapshot is 0, so the first paint is the first three and that is also what
  // a reader with JavaScript off keeps. The client snapshot is memoised at module scope:
  // `getSnapshot` returning a fresh random each call would never settle and React would
  // re-render for ever.
  const seed = useSyncExternalStore(subscribeNever, clientSeed, serverSeed);
  const presets = presetsFor(seed);

  const busy = phase === "posting" || phase === "streaming" || phase === "recovering";
  const breaks = threadBreaks(stack.cards);
  const running = pendingCard(stack);

  return (
    // A column that takes whatever height its host has left, with one scrolling child.
    // `flex-1` and not `h-full`: both hosts are flex columns with a header above this, and
    // `h-full` would resolve to the whole box and push the composer past the bottom by the
    // height of that header. The hosts own the height because they are the two that know
    // what else is on the screen.
    //
    // `min-h-0` here and on the child is what makes the scrolling work at all -- a flex
    // item's default `min-height: auto` refuses to shrink below its content, so the
    // overflow would land on the page instead of inside the box.
    <div className="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col">
      {/* The transcript, and the only thing on this surface that scrolls.

          **No gutter hack.** The first version wore `-mr-2 pr-2` to keep the scrollbar off
          the prose, on the reasoning that the padding cancels the margin. It does not: a
          negative margin widens the *box* and the padding then sits inside the widened box,
          so `measure_layout.py` reported 403px of content in a 395px container with nothing
          to scroll, at all three widths and in both locales -- byte for byte the defect the
          composer's `-mx-3` caused two commits ago, reintroduced eight lines below a
          comment describing it. The scrollbar takes its own width from the padding box and
          that is fine. */}
      <div
        ref={viewport}
        // Read before the content grows, never after: this is the only place that decides
        // whether the effect above is allowed to move the box.
        onScroll={(event) => {
          following.current = atBottom(event.currentTarget);
        }}
        className="min-h-0 flex-1 space-y-4 overflow-y-auto"
      >

      {detail !== null ? <p className="text-fg-muted text-sm">{detail}</p> : null}

      {phase === "busy" && running !== null && running.run_id !== null ? (
        <button
          type="button"
          className={buttonClass("secondary", "h-7 px-2 text-xs")}
          onClick={() => {
            setDetail(null);
            void recover(running.card_id, running.run_id ?? "", false);
          }}
        >
          {t("chat.busy.recover")}
        </button>
      ) : null}

      {/* Oldest first, which followed the composer moving to the bottom rather than
          being a separate opinion: the rule is that the answer to the question just asked
          sits against the input. With the input at the top that meant reversing the
          stack; with it at the bottom it means not reversing. Reversing *and* moving would
          have put the newest card as far from the composer as it can get. */}
      {stack.cards.map((card) => (
          <AnswerCard
            key={card.card_id}
            card={card}
            events={card.card_id === activeId ? events : []}
            active={card.card_id === activeId}
            // `settled` rather than letting the trail infer it: the last event before an
            // answer is `verifying`, so a turn stuck there is indistinguishable from one
            // that finished. Read off **this** card rather than off the active one -- the
            // trail only renders for the active card, so the two agree wherever the value
            // is read, and one of them is right by construction.
            settled={card.answer !== null}
            newThread={breaks.has(card.card_id)}
            locale={locale}
          t={t}
        />
      ))}
      </div>
      {/* The composer, and it is a band rather than another card.

          It was a `Panel` at the **top** of the stack, which read as the first thing in a
          list of things rather than as the place you type. It then sat last and `sticky
          bottom-0`, which was right about where it belongs and wrong about the mechanism:
          it is now the last row of a flex column whose middle row scrolls, so it holds the
          bottom because there is nothing below it rather than because it is pinned over
          something. A `sticky` element inside a new `overflow-y-auto` parent sticks to
          *that* box, which is the same class of mistake as the `-mx-3` below and just as
          invisible to `measure_layout.py`.

          **No negative margins that are not cancelled.** The first version wore `-mx-3` to
          take the rule to the panel's padding edges, and this element's parent is
          `max-w-3xl mx-auto` rather than the padded panel -- so the band came out 24px
          wider than its container and `measure_layout.py` reported 407px of content in a
          395px box with nothing to scroll, at every width and in both locales. A rule that
          stops inside the padding is a smaller problem than content nobody can reach. */}
      <div className="mt-2 shrink-0 border-t border-border bg-page pt-3">
        <form
          className="space-y-2"
          onSubmit={(submit) => {
            submit.preventDefault();
            void ask(question);
          }}
        >
          <div className="flex gap-2">
            <input
              className={
                "h-8 flex-1 rounded-control border border-control-edge bg-transparent px-2 " +
                "text-sm outline-none focus-visible:outline-2 focus-visible:outline-offset-2 " +
                "focus-visible:outline-fg-interactive disabled:opacity-50"
              }
              placeholder={t("chat.placeholder")}
              value={question}
              onChange={(change) => setQuestion(change.target.value)}
              maxLength={2000}
              disabled={busy}
            />
            {/* `primary`, because it is the one action this surface exists for -- the
                brief's "at most one per view", spent here. It wore an ad-hoc
                `border-rule label` before, which is the fourth spelling of section 5's
                numbers that `buttonClass` exists to prevent. */}
            <button className={buttonClass("primary")} type="submit" disabled={busy}>
              {busy ? t("chat.sending") : t("chat.send")}
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {presets.map((key) => (
              <button
                key={key}
                type="button"
                className={buttonClass("secondary", "h-7 px-2 text-xs")}
                disabled={busy}
                onClick={() => {
                  setQuestion(t(key));
                  void ask(t(key));
                }}
              >
                {t(key)}
              </button>
            ))}
          </div>
        </form>
      </div>
    </div>
  );
}

async function problemDetail(response: Response, fallback: string): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body) {
      return String((body as { detail: unknown }).detail);
    }
  } catch {
    /* fall through */
  }
  return fallback;
}

/** Never changes after mount, so the store needs no subscription. */
function subscribeNever(): () => void {
  return () => {};
}

let memoisedSeed: number | null = null;

/** One random index per page load, memoised so `getSnapshot` is stable. */
function clientSeed(): number {
  memoisedSeed ??= Math.floor(Math.random() * CHAT_PRESETS.length);
  return memoisedSeed;
}

/** What the server renders, and what a client without JavaScript keeps. */
function serverSeed(): number {
  return 0;
}
