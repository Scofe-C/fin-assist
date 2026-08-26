/**
 * The three fixed steps, and the tool names that must never reach them.
 *
 * `ProgressTrail` rendered `calling get_quotes` from Unit 7b-1 until this unit -- a
 * recorded violation of the one thing FRONTEND_BRIEF.md section 9 forbids by name. These
 * tests guard the replacement, and the first of them guards the rule rather than the
 * implementation, so a later change that reintroduces a tool name has to delete an
 * assertion that says why.
 */

import { describe, expect, it } from "vitest";

import type { TurnProgress } from "../components/chat/ProgressTrail";
import { STEP_KEYS, steps } from "../lib/progress";

function event(kind: string, overrides: Partial<TurnProgress> = {}): TurnProgress {
  // `conversation_id` is here because the type requires it, and it is deliberately
  // never read by `steps`: which thread a turn belongs to says nothing about which of
  // the three steps it is on. If a later change makes the trail depend on it, that is
  // a decision and the factory is where it shows up.
  return {
    kind,
    run_id: 7,
    conversation_id: 3,
    seq: 1,
    tool: "get_positions",
    ok: null,
    ...overrides,
  };
}

describe("steps", () => {
  it("never derives anything from the tool name", () => {
    // The rule, asserted structurally. Two event streams differing *only* by tool must
    // produce identical output, so no future branch can key off it without failing here.
    const a = [event("tool_call", { tool: "get_positions" })];
    const b = [event("tool_call", { tool: "something_else_entirely" })];
    expect(steps(a, false)).toEqual(steps(b, false));

    // And the output carries message keys only -- no tool string can travel inside one.
    for (const step of steps(a, false)) {
      expect(STEP_KEYS).toContain(step.key);
    }
  });

  it("always returns the three steps, so the panel never reflows", () => {
    // Fixed height from the first paint is the point. A growing list pushes the question
    // off screen at rail width, and a progress display that moves what you were reading
    // is worse than none.
    for (const [events, settled] of [
      [[], false],
      [[event("run_started")], false],
      [[event("verifying")], true],
    ] as const) {
      expect(steps(events, settled)).toHaveLength(3);
      expect(steps(events, settled).map((s) => s.key)).toEqual([...STEP_KEYS]);
    }
  });

  it("puts reading first, then checking, then done", () => {
    expect(steps([event("run_started")], false)[0].state).toBe("active");
    expect(steps([event("tool_result", { ok: true })], false)[0].state).toBe("active");

    const checking = steps([event("tool_result", { ok: true }), event("verifying")], false);
    expect(checking[0].state).toBe("done");
    expect(checking[1].state).toBe("active");
    expect(checking[2].state).toBe("pending");
  });

  it("needs `settled` because the stream cannot say the turn finished", () => {
    // The last event before an answer is `verifying`, so a turn stuck at verification
    // looks identical to one that completed. Guessing from the event would render "done"
    // for a run that never answered -- which is the shape this codebase calls a stopped
    // run reading as a short successful one.
    const stuck = steps([event("verifying")], false);
    const finished = steps([event("verifying")], true);

    expect(stuck[2].state).toBe("pending");
    expect(finished.every((s) => s.state === "done")).toBe(true);
  });

  it("does not walk backwards when an unrecognised event arrives last", () => {
    // The vocabulary is additive by contract, so a client from before a kind existed will
    // meet one. Reading only the most recent event would let a trailing unknown drag the
    // display back to step one, which reads as the turn restarting.
    const events = [event("verifying"), event("some_kind_from_the_future")];
    expect(steps(events, false)[1].state).toBe("active");
    expect(steps(events, false)[0].state).toBe("done");
  });

  it("treats compaction as part of reading rather than a step of its own", () => {
    // An internal memory operation with no meaning to a reader. Section 9's three steps
    // are a promise about what the turn is doing on the reader's behalf, not a trace of
    // the runtime.
    expect(steps([event("compacting")], false)).toEqual(steps([event("tool_call")], false));
  });

  it("does not report a failed tool as a failed turn", () => {
    // A tool error is fed back and retried, so a failure mid-turn is not a failure of the
    // turn. Showing one reports a problem to a reader who can do nothing about it and
    // whose answer is very likely still coming -- and `StepState` has no `failed` member
    // precisely so that a component cannot invent this.
    const failed = steps([event("tool_result", { ok: false })], false);
    expect(failed.map((s) => s.state)).toEqual(["active", "pending", "pending"]);
  });
});
