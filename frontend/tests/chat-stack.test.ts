import { readFileSync } from "node:fs";
/**
 * The card stack: what a card is, when one is dropped, which one is recoverable, and
 * what a stored blob is allowed to be.
 *
 * Every assertion here was written and then broken on purpose -- the named rule
 * deleted from `lib/chat-stack.ts`, the test re-run, red confirmed, the file restored
 * from a copy. Unit 45 shipped three tests of which two proved nothing and stayed green
 * after deleting the thing they named, so a test in this area now costs a mutation as
 * well as a run.
 */

import { describe, expect, it } from "vitest";

import {
  CHAT_PRESETS,
  MAX_CARDS,
  PRESETS_SHOWN,
  STACK_VERSION,
  cardState,
  cardStatus,
  clockLabel,
  dropCard,
  emptyStack,
  endThread,
  noteIds,
  openCard,
  pendingCard,
  presetsFor,
  readStack,
  settleCard,
  threadBreaks,
  type Card,
  type ChatAnswer,
  type Stack,
  writeStack,
} from "../lib/chat-stack";

function answer(overrides: Partial<ChatAnswer> = {}): ChatAnswer {
  return {
    conversation_id: 3,
    cost_usd: "0.004100",
    fallback: null,
    findings: [],
    outcome: "completed",
    reason: null,
    run_id: 7,
    status: "answered",
    text: "BTCUSDT last traded at 61250.10.",
    tool_calls: [],
    verification: "passed",
    ...overrides,
  };
}

function ask(stack: Stack, id: string, question = "what is BTCUSDT trading at?"): Stack {
  return openCard(stack, {
    card_id: id,
    question,
    asked_at: "2026-08-26T09:15:00Z",
  });
}

describe("cardState", () => {
  it("separates a turn still running from one that can never be read back", () => {
    // The two look identical on the card -- no answer either way -- and the difference
    // is whether a run id was ever learned. Collapsing them either promises an answer
    // that is not coming or throws away a turn that was paid for.
    const base: Card = {
      card_id: "a",
      question: "q",
      asked_at: "2026-08-26T09:15:00Z",
      conversation_id: null,
      run_id: null,
      answer: null,
      away: false,
    };
    expect(cardState(base)).toBe("orphaned");
    expect(cardState({ ...base, run_id: "7" })).toBe("pending");
    expect(cardState({ ...base, answer: answer() })).toBe("settled");
    // An answer wins over a missing run id: a settled card is settled however it got
    // there, and a run id is not what makes an answer readable once it is in hand.
    expect(cardState({ ...base, run_id: null, answer: answer() })).toBe("settled");
  });
});

describe("cardStatus", () => {
  const base: Card = {
    card_id: "a",
    question: "q",
    asked_at: "2026-08-26T09:15:00Z",
    conversation_id: null,
    run_id: null,
    answer: null,
    away: false,
  };

  it("says nothing while a trail is moving, and speaks the moment it stops", () => {
    // The defect this pins was found by driving the page: a stack restored with a turn
    // in flight made that card active, active suppressed the sentence, and the trail it
    // deferred to renders nothing without events. The card polled for a minute in
    // silence.
    const pending = { ...base, run_id: "7" };
    expect(cardStatus(pending, { active: true, hasTrail: true })).toBe("none");
    expect(cardStatus(pending, { active: true, hasTrail: false })).toBe("running");
    expect(cardStatus(pending, { active: false, hasTrail: false })).toBe("running");
  });

  it("does not call a card orphaned in the second before its id arrives", () => {
    // Same card, and what separates the two answers is whether this page is the one
    // that asked. A refusal that undoes itself one event later is worse than silence.
    expect(cardStatus(base, { active: true, hasTrail: false })).toBe("none");
    expect(cardStatus(base, { active: false, hasTrail: false })).toBe("orphaned");
  });

  it("lets the answer speak for itself whatever else is true", () => {
    const settled = { ...base, run_id: "7", answer: answer() };
    expect(cardStatus(settled, { active: true, hasTrail: true })).toBe("none");
    expect(cardStatus(settled, { active: false, hasTrail: false })).toBe("none");
  });
});

describe("openCard and dropCard", () => {
  it("drops the card a refusal left behind, and only that one", () => {
    // The four refusals return before the stream opens, so no run exists and none ever
    // will. A card left behind can never settle and can never be recovered.
    let stack = ask(emptyStack(), "a");
    stack = ask(stack, "b");
    stack = dropCard(stack, "b");
    expect(stack.cards.map((card) => card.card_id)).toEqual(["a"]);
    // A card id that is not there changes nothing rather than emptying the stack.
    expect(dropCard(stack, "zzz").cards).toHaveLength(1);
  });

  it("keeps the newest cards when the cap is reached, not the oldest", () => {
    let stack = emptyStack();
    for (let index = 0; index < MAX_CARDS + 3; index += 1) stack = ask(stack, `c${index}`);
    expect(stack.cards).toHaveLength(MAX_CARDS);
    expect(stack.cards[0]?.card_id).toBe("c3");
    expect(stack.cards[MAX_CARDS - 1]?.card_id).toBe(`c${MAX_CARDS + 2}`);
  });
});

describe("noteIds", () => {
  it("puts the thread on the stack as well as on the card", () => {
    // Two readers, two reasons. The stack's copy is what the *next* question continues;
    // the card's is which conversation this answer belonged to, which is what
    // `threadBreaks` reads after the thread itself has moved on.
    const stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7", conversation_id: "5732" });
    expect(stack.thread_id).toBe("5732");
    expect(stack.cards[0]?.run_id).toBe("7");
    expect(stack.cards[0]?.conversation_id).toBe("5732");
  });

  it("leaves an id it was not given alone", () => {
    // Progress frames carry the thread on every event and the run id on one, so a later
    // frame must not blank the run id back out by arriving without it.
    let stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7", conversation_id: "5732" });
    stack = noteIds(stack, "a", { conversation_id: "5732" });
    expect(stack.cards[0]?.run_id).toBe("7");
  });
});

describe("settleCard", () => {
  it("marks away only when the caller says so", () => {
    // The recovery loop cannot tell the two apart from inside: a reload landing on a
    // finished run and a dropped stream landing on one are the same poll. Only the
    // first is "completed while you were away".
    const stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7" });
    expect(settleCard(stack, "a", answer()).cards[0]?.away).toBe(false);
    expect(settleCard(stack, "a", answer(), true).cards[0]?.away).toBe(true);
  });

  it("settles the named card and not the newest", () => {
    let stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7" });
    stack = ask(stack, "b");
    stack = settleCard(stack, "a", answer());
    expect(cardState(stack.cards[0] as Card)).toBe("settled");
    expect(cardState(stack.cards[1] as Card)).toBe("orphaned");
  });
});

describe("pendingCard", () => {
  it("is the newest recoverable card, and ignores the orphaned one above it", () => {
    // Only one turn runs at a time. An older pending card is one this client navigated
    // away from, and a card with no run id is not recoverable at all -- polling either
    // spends a minute of the reader's session on the wrong run.
    let stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7" });
    stack = noteIds(ask(stack, "b"), "b", { run_id: "8" });
    stack = ask(stack, "c");
    expect(pendingCard(stack)?.card_id).toBe("b");
    expect(pendingCard(settleCard(stack, "b", answer()))?.card_id).toBe("a");
    expect(pendingCard(emptyStack())).toBeNull();
  });
});

describe("threadBreaks", () => {
  it("marks the card that opened a conversation the one above it was not part of", () => {
    // What the reader needs to know is which questions the model can still see: a
    // refusal at MAX_TURNS ends a thread, the cards stay, and nothing else on screen
    // says the follow-up below the line cannot refer to anything above it.
    let stack = noteIds(ask(emptyStack(), "a"), "a", { conversation_id: "1" });
    stack = noteIds(ask(stack, "b"), "b", { conversation_id: "1" });
    stack = noteIds(ask(stack, "c"), "c", { conversation_id: "2" });
    expect([...threadBreaks(stack.cards)]).toEqual(["c"]);
  });

  it("reads across a card that never learned its thread rather than through it", () => {
    // An orphaned card in the middle is not a boundary in either direction. Both halves
    // are needed: with the same thread on both sides nothing broke, and with different
    // threads on both sides something did -- a null that overwrote the last known id
    // would report a break in the first case or hide one in the second.
    let same = noteIds(ask(emptyStack(), "a"), "a", { conversation_id: "1" });
    same = ask(same, "b");
    same = noteIds(ask(same, "c"), "c", { conversation_id: "1" });
    expect([...threadBreaks(same.cards)]).toEqual([]);

    let moved = noteIds(ask(emptyStack(), "a"), "a", { conversation_id: "1" });
    moved = ask(moved, "b");
    moved = noteIds(ask(moved, "c"), "c", { conversation_id: "2" });
    expect([...threadBreaks(moved.cards)]).toEqual(["c"]);
  });

  it("never marks the first card", () => {
    const stack = noteIds(ask(emptyStack(), "a"), "a", { conversation_id: "9" });
    expect(threadBreaks(stack.cards).has("a")).toBe(false);
  });
});

describe("endThread", () => {
  it("forgets the thread and keeps every card", () => {
    let stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7", conversation_id: "5732" });
    stack = settleCard(stack, "a", answer());
    stack = endThread(stack);
    expect(stack.thread_id).toBeNull();
    expect(stack.cards).toHaveLength(1);
    // And the card keeps the id it ran under, which is what the boundary is drawn from.
    expect(stack.cards[0]?.conversation_id).toBe("5732");
  });
});

describe("readStack", () => {
  it("round-trips what writeStack produced", () => {
    let stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7", conversation_id: "5732" });
    stack = settleCard(stack, "a", answer(), true);
    expect(readStack(writeStack(stack))).toEqual(stack);
  });

  it("refuses a blob from another version outright", () => {
    // Same posture as `evals/cases.py` refusing an unknown assertion key. A blob written
    // under other rules is read by guessing, and guessing puts a half-understood answer
    // on screen under a real run id.
    const stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7" });
    const foreign = JSON.stringify({ ...stack, version: STACK_VERSION + 1 });
    expect(readStack(foreign)).toEqual(emptyStack());
  });

  it("refuses the whole stack when one card is malformed", () => {
    const stack = ask(emptyStack(), "a");
    const damaged = JSON.stringify({
      ...stack,
      cards: [...stack.cards, { card_id: "b", asked_at: "2026-08-26T09:16:00Z" }],
    });
    expect(readStack(damaged).cards).toEqual([]);
  });

  it("reads nothing, unparseable text and a non-array as empty", () => {
    expect(readStack(null)).toEqual(emptyStack());
    expect(readStack("{not json")).toEqual(emptyStack());
    expect(readStack(JSON.stringify({ version: STACK_VERSION, cards: "no" }))).toEqual(
      emptyStack(),
    );
  });

  it("keeps a settled answer distinguishable from a pending one across the round trip", () => {
    // The field that separates the three card states is the one a lenient parser would
    // quietly normalise away.
    let stack = noteIds(ask(emptyStack(), "a"), "a", { run_id: "7" });
    stack = ask(stack, "b");
    stack = settleCard(stack, "a", answer());
    const back = readStack(writeStack(stack));
    expect(back.cards.map((card) => cardState(card))).toEqual(["settled", "orphaned"]);
  });
});

describe("clockLabel", () => {
  it("reads midnight as 00:05 in both locales and in ASCII", () => {
    // The 24-hour cycle is what is being pinned, and the locale pair is how it is
    // visible: with no hour-cycle option at all this Node renders "12:05 AM" for `en`
    // and "00:05" for `zh`, so the clock on a card would change shape with the language.
    // `hourCycle: "h23"` and `hour12: false` are indistinguishable here -- measured, and
    // this test deliberately does not claim a difference it cannot see. The time zone is
    // passed in so the assertion is about the rule and not about the box it runs on.
    const en = clockLabel("2026-08-26T00:05:00Z", "en", "UTC");
    const zh = clockLabel("2026-08-26T00:05:00Z", "zh", "UTC");
    expect(en).toBe("00:05");
    expect(zh).toBe("00:05");
    // Digits and a colon, so this string never needs a message catalogue -- and nothing
    // non-ASCII can reach a component through it.
    expect(zh === null ? "" : /^[0-9:]+$/.test(zh)).toBe(true);
  });

  it("reads the afternoon on the 24-hour clock", () => {
    expect(clockLabel("2026-08-26T14:05:00Z", "en", "UTC")).toBe("14:05");
  });

  it("answers null for a stamp it cannot read", () => {
    // A damaged blob must not render "Invalid Date" beside a real run id.
    expect(clockLabel("not a time", "en", "UTC")).toBeNull();
  });
});

describe("presetsFor", () => {
  it("offers three of the nine", () => {
    expect(presetsFor(0)).toHaveLength(PRESETS_SHOWN);
    expect(new Set(presetsFor(0)).size).toBe(PRESETS_SHOWN);
  });

  it("gives the first three on the seed the server renders with", () => {
    // Seed 0 is what both sides produce before the effect runs, so the first paint and
    // the hydrated tree agree. A different answer here is a hydration mismatch.
    expect(presetsFor(0)).toEqual(CHAT_PRESETS.slice(0, PRESETS_SHOWN));
  });

  it("moves the window with the seed and wraps at the end", () => {
    expect(presetsFor(1)[0]).toBe(CHAT_PRESETS[1]);
    // The last seed wraps rather than running short, which is the case a slice would
    // have got wrong: three from index 8 of nine is one item, not three.
    const last = presetsFor(CHAT_PRESETS.length - 1);
    expect(last).toHaveLength(PRESETS_SHOWN);
    expect(last[0]).toBe(CHAT_PRESETS[CHAT_PRESETS.length - 1]);
    expect(last[1]).toBe(CHAT_PRESETS[0]);
  });

  it("survives a seed outside the range in either direction", () => {
    expect(presetsFor(CHAT_PRESETS.length * 3)).toEqual(presetsFor(0));
    expect(presetsFor(-1)).toEqual(presetsFor(CHAT_PRESETS.length - 1));
  });

  it("names keys both catalogues carry", () => {
    for (const locale of ["en", "zh"]) {
      const messages = JSON.parse(
        readFileSync(new URL(`../messages/${locale}.json`, import.meta.url), "utf8"),
      ) as Record<string, string>;
      for (const key of CHAT_PRESETS) {
        expect(messages[key], `${locale} ${key}`).toBeTruthy();
      }
    }
  });
});
