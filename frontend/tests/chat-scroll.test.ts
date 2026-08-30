import { describe, expect, it } from "vitest";

import { STICK_TOLERANCE_PX, atBottom } from "../lib/chat-scroll";

describe("atBottom: whether the transcript is still following", () => {
  const box = (scrollTop: number, scrollHeight = 2000, clientHeight = 600) => ({
    scrollTop,
    scrollHeight,
    clientHeight,
  });

  it("is true at the bottom and false a screen above it", () => {
    expect(atBottom(box(1400))).toBe(true);
    expect(atBottom(box(800))).toBe(false);
  });

  it("answers true for a box with nothing to scroll", () => {
    // The start of every conversation. A reader who has scrolled nowhere has not scrolled
    // away, and the opposite answer means the first answer never scrolls into view.
    expect(atBottom(box(0, 400, 600))).toBe(true);
    expect(atBottom(box(0, 600, 600))).toBe(true);
  });

  it("survives the fractional pixel a zoomed browser reports", () => {
    // The reason the tolerance is not zero. An exact comparison makes the transcript stop
    // following on any machine whose device pixel ratio is not an integer -- and it does it
    // on that machine only, so it reads as a ghost.
    expect(atBottom(box(1399.5))).toBe(true);
  });

  it("has a tolerance that is a band rather than a licence", () => {
    // Both sides of the edge, because a tolerance wide enough to swallow a deliberate
    // scroll is the same defect as no tolerance at all, pointed the other way.
    expect(atBottom(box(2000 - 600 - STICK_TOLERANCE_PX))).toBe(true);
    expect(atBottom(box(2000 - 600 - STICK_TOLERANCE_PX - 1))).toBe(false);
  });

  it("takes the tolerance as an argument so the number is not two numbers", () => {
    expect(atBottom(box(1000), 0)).toBe(false);
    expect(atBottom(box(1400), 0)).toBe(true);
  });
});
