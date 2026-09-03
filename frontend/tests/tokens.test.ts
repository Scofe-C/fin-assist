/**
 * `styles/tokens.css`, checked as data rather than trusted as prose.
 *
 * The file has to state the dark palette twice -- once for `[data-theme="dark"]`,
 * once for `:root:not([data-theme])` inside a `prefers-color-scheme` query --
 * because CSS cannot share one declaration block across an at-rule boundary. The
 * file says so in a comment, and a comment is not a guard: the two lists would
 * drift at the first token anybody added, and the symptom would be one theme
 * silently correct and the other not, in whichever mode the author was not
 * looking at.
 *
 * These read the real file, so they also catch a token added to light with no dark
 * value at all -- which under `var()` inheritance does not error, it just renders
 * the light colour on a dark surface.
 */

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { ALLOCATION_SLOTS } from "../lib/board";

const SOURCE = readFileSync(new URL("../styles/tokens.css", import.meta.url), "utf8");

/**
 * The rules, with the commentary removed.
 *
 * Not tidiness: that file explains its own duplication in prose, so a naive
 * search for a selector finds the sentence saying the selector is deliberately
 * absent. Stripping first means every assertion below is about CSS that a browser
 * would act on, which is the only thing worth asserting.
 */
const CSS = SOURCE.replace(/\/\*[\s\S]*?\*\//g, "");

/** The declarations inside the first block whose selector line matches. */
function block(selector: string): Record<string, string> {
  const at = CSS.indexOf(selector);
  expect(at, `selector not found: ${selector}`).toBeGreaterThan(-1);
  const open = CSS.indexOf("{", at);
  const close = CSS.indexOf("}", open);
  const body = CSS.slice(open + 1, close);
  const out: Record<string, string> = {};
  for (const line of body.split("\n")) {
    const m = /^\s*(--[a-z0-9-]+)\s*:\s*([^;]+);/.exec(line);
    if (m) out[m[1]] = m[2].trim();
  }
  return out;
}

/** Whether the Tailwind bridge aliases a token at all. */
function bridgeHas(alias: string): boolean {
  return CSS.slice(CSS.indexOf("@theme inline")).includes(`${alias}: var(`);
}

const light = block(":root {");
const darkAttribute = block('[data-theme="dark"] {');
const darkSystem = block(":root:not([data-theme]) {");

describe("tokens.css", () => {
  it("states a light palette at all", () => {
    // A floor under the rest: every assertion below is about agreement between
    // sets, and two empty sets agree. This is the boring half, and the boring
    // half is the half that breaks.
    expect(Object.keys(light).length).toBeGreaterThanOrEqual(13);
    expect(light["--fg-up"]).toMatch(/^#[0-9A-Fa-f]{6}$/);
  });

  it("gives every light token a dark value", () => {
    expect(Object.keys(darkAttribute).sort()).toEqual(Object.keys(light).sort());
  });

  it("states the same dark values in both places it has to state them", () => {
    // The duplication the file's comment admits to, held to account.
    expect(darkSystem).toEqual(darkAttribute);
  });

  it("actually changes every token between the modes", () => {
    // A dark block that copied a light value would pass the key-set check above
    // and render an unreadable cell. Every one of these is a deliberate second
    // choice, so none of them may be equal.
    for (const name of Object.keys(light)) {
      expect(darkAttribute[name], `${name} is the same in both modes`).not.toBe(light[name]);
    }
  });

  it("has no light-mode override block, because :root already is one", () => {
    // Picking light writes the attribute, which stops the system query matching,
    // and `:root` is already the light palette. A fourth block would be a fourth
    // thing to keep in step for no behaviour -- so its absence is load-bearing.
    expect(CSS).not.toContain('[data-theme="light"]');
  });

  it("bridges to Tailwind through var() and never a literal", () => {
    // `@theme inline` substitutes its value into every utility, so a hex here
    // would be baked in at build time and no override could reach it. This is
    // the one mistake in this file that dark mode could not survive.
    const bridge = CSS.slice(CSS.indexOf("@theme inline"));
    // `[a-z0-9-]+` and not `[a-z-]+`: the categorical slots are numbered, and the
    // narrower pattern silently matched none of them -- an alias list that skips the
    // eight newest entries still passes a count check written against thirteen.
    const aliases = [...bridge.matchAll(/--color-[a-z0-9-]+:\s*([^;]+);/g)].map((m) =>
      m[1].trim(),
    );
    expect(aliases.length).toBeGreaterThanOrEqual(13);
    for (const value of aliases) expect(value).toMatch(/^var\(--[a-z0-9-]+\)$/);
  });

  it("gives the categorical palette exactly the slots the code assigns", () => {
    // `AllocationBar` maps slice index to `bg-cat-N`, so a missing token is a segment
    // painted with no colour at all -- invisible, and indistinguishable from a segment
    // that failed to draw, which is the case `board.allocation` drops zero shares to avoid.
    const slots = Object.keys(light).filter((name) => /^--cat-\d+$/.test(name));
    expect(slots.sort()).toEqual(
      Array.from({ length: ALLOCATION_SLOTS }, (_, i) => `--cat-${i + 1}`).sort(),
    );
    for (const name of slots) expect(bridgeHas(`--color${name.slice(1)}`)).toBe(true);
  });

  it("keeps red and green out of the categorical palette, in both modes", () => {
    // The rule the palette exists under: hue may carry identity, but the up/down pair
    // means gain and loss and may mean nothing else. Reusing either as "series 4" would
    // put a colour that means *lost money* on a holding that merely sits third by weight.
    const reserved = (mode: Record<string, string>) =>
      [mode["--fg-up"], mode["--fg-down"]].map((hex) => hex.toUpperCase());
    for (const mode of [light, darkAttribute]) {
      for (const [name, hex] of Object.entries(mode)) {
        if (!/^--cat-\d+$/.test(name)) continue;
        expect(reserved(mode), `${name} reuses a money-direction hue`).not.toContain(
          hex.toUpperCase(),
        );
      }
    }
  });
});

/**
 * WCAG relative luminance, so a contrast claim is computed rather than asserted.
 *
 * The formula rather than a hard-coded ratio per pair: a hard-coded number is a comment
 * that lies as soon as a hex changes, and the whole point of reading the real file is
 * that nothing here restates what the file says.
 */
function luminance(hex: string): number {
  const h = hex.replace("#", "");
  // A colour channel is not money. The rule exists because a decimal string parsed
  // outside lib/money.ts is a float where a Decimal belongs; this is a base-16 digit pair
  // for an integer 0-255 with no precision to lose, and a helper for it in `money.ts`
  // would put colour arithmetic in the one module whose whole subject is money. The
  // disable is the narrowest scope there is -- a file-wide exemption would let a test
  // dodge the real rule, and `Number.parseInt` would dodge the rule while keeping the
  // behaviour, which this codebase already calls out by name.
  //
  // The directive sits immediately above the code on purpose: `eslint-disable-next-line`
  // applies to the *literal* next line, so explanation placed after it lands on a comment
  // and the rule still fires. That is how this was first written and it failed.
  // eslint-disable-next-line no-restricted-globals
  const channels = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const linear = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe("control boundaries are visible", () => {
  /**
   * The defect this exists for was reported as "there is no button to go back", and the
   * button was there. Its border was `--border` at **1.18:1** against the page, which is
   * a hairline: correct for a table row separator and invisible on a control. Every
   * bordered control in the product had the same border.
   *
   * WCAG 1.4.11 wants 3:1 for the visual boundary of a user interface component. A prose
   * invariant would have rotted at the first token anybody adjusted, which is the same
   * argument the rest of this file makes for reading the real CSS.
   */
  const MODES = [
    [":root", "light"],
    ['[data-theme="dark"]', "dark"],
  ] as const;

  it.each(MODES)("--control-edge clears 3:1 against the page in %s mode", (selector) => {
    const tokens = block(selector);
    const ratio = contrast(tokens["--page"], tokens["--control-edge"]);
    expect(
      ratio,
      `--control-edge ${tokens["--control-edge"]} is ${ratio.toFixed(2)}:1 against ` +
        `${tokens["--page"]}; WCAG 1.4.11 wants 3:1 for a control's boundary`,
    ).toBeGreaterThanOrEqual(3);
  });

  it.each(MODES)("--fg-subtle clears 3:1 against both backgrounds in %s mode", (selector) => {
    // Decision 9, and it took a measurement to settle because the recorded numbers
    // disagreed: 2.81 and 2.56 were both real and were the same colour against
    // `--surface` and against `--page`. Dark was already over the line at 3.45, so this
    // only ever moved light -- from #9A9A9A to #8C8C8C, the **lightest** grey that clears
    // 3.0 on both, because the token's job is de-emphasis and every step darker spends
    // some of it.
    //
    // Both backgrounds, unlike `--control-edge` above, which asks about `--page` alone.
    // A greyed table row sits on `--surface` inside a panel and the same ink appears on
    // the page behind it, so the weaker of the two is the one that has to clear.
    const tokens = block(selector);
    for (const bg of ["--page", "--surface"] as const) {
      const ratio = contrast(tokens[bg], tokens["--fg-subtle"]);
      expect(
        ratio,
        `--fg-subtle ${tokens["--fg-subtle"]} is ${ratio.toFixed(2)}:1 against ` +
          `${bg} ${tokens[bg]}`,
      ).toBeGreaterThanOrEqual(3);
    }
  });

  it.each(MODES)("--fg-subtle stays de-emphasis and does not become --fg-muted", (selector) => {
    // The upper bound, and it is the half that keeps the raise honest. `--fg-subtle`
    // exists to say "this is here and it is not what you are reading"; a token pushed up
    // until it satisfies every rule is a token that has stopped doing its job, and the
    // page would have two indistinguishable greys where it wanted a hierarchy.
    const tokens = block(selector);
    const subtle = contrast(tokens["--surface"], tokens["--fg-subtle"]);
    const muted = contrast(tokens["--surface"], tokens["--fg-muted"]);
    expect(subtle).toBeLessThan(muted);
    // And it is not `--control-edge` either. Same intent as the `--border` check below:
    // one hex shared between two tokens reads as one decision, and the next person to
    // change a control's boundary would move an ink colour with it.
    expect(tokens["--fg-subtle"]).not.toBe(tokens["--control-edge"]);
  });

  it.each(MODES)("--border stays a hairline in %s mode, well under it", (selector) => {
    // The boring half, and the half that keeps the split honest. If somebody "fixes"
    // contrast by raising `--border`, every pair of table rows gets a heavy grey line and
    // the hairline the brief asks for is gone -- so this asserts it stays faint. Two
    // tokens, two jobs, and neither may drift into the other's range.
    const tokens = block(selector);
    expect(contrast(tokens["--page"], tokens["--border"])).toBeLessThan(2);
  });

  it.each(MODES)("the two are genuinely different values in %s mode", (selector) => {
    const tokens = block(selector);
    expect(tokens["--control-edge"]).not.toBe(tokens["--border"]);
  });

  it("separates a measured extreme from the axis without using hue", () => {
    // Every string on the P&L chart wore `.label`, so a figure read off the series looked
    // like the axis furniture beside it. The fix must not reach for colour: `--fg-up` and
    // `--fg-down` mean gain and loss, and a green high beside a red low would call this
    // window's peak a profit and its trough a loss -- on a portfolio up all month both are
    // profits. Ink weight, case and a marker instead, which is the same escape freshness
    // and alert state take.
    const chart = readFileSync(
      new URL("../components/board/PnlChart.tsx", import.meta.url),
      "utf8",
    );
    const extreme = chart.slice(chart.indexOf("function ExtremeLabel"));
    const body = extreme.slice(0, extreme.indexOf("export function PnlChart"));
    expect(body).toContain("text-fg");
    expect(body).not.toContain("text-fg-muted");
    for (const hue of ["fg-up", "fg-down", "fill-up", "fill-down"]) {
      expect(body, `extreme labels must not wear ${hue}`).not.toContain(hue);
    }
  });

  it.each(MODES)("--grid sits above the hairline and under the zero line in %s", (selector) => {
    // The third line weight, and the same argument as the second one. A hairline works
    // between two rows of text because the text locates it; drawn across the empty middle
    // of a chart it locates nothing, and `--border` there measured as no grid at all. The
    // upper bound matters just as much: the zero line wears `--fg-subtle` and is the one
    // line on that chart that means something, so a grid drifting up to meet it would take
    // the meaning away without changing a single number.
    const tokens = block(selector);
    const grid = contrast(tokens["--surface"], tokens["--grid"]);
    const hairline = contrast(tokens["--surface"], tokens["--border"]);
    const zero = contrast(tokens["--surface"], tokens["--fg-subtle"]);
    expect(grid, `--grid ${tokens["--grid"]} is ${grid.toFixed(2)}:1`).toBeGreaterThan(
      hairline,
    );
    expect(grid).toBeLessThan(zero);
    expect(grid).toBeGreaterThanOrEqual(1.5);
  });
});

describe("an unavailable control still says which control it is", () => {
  /**
   * The second time a token below its contrast floor was reported as a control not existing.
   * The first was `--border` at 1.18:1 -- "there is no button to go back", and there was one.
   * This one was "why are there W M Y but no H and D": `1H` and `1D` were rendered, dashed and
   * pressable, with their labels in `--fg-subtle` at **2.81:1** against the surface they sit
   * on. Below even the 3:1 large-text allowance, and beside a filled `1M` they read as
   * decoration rather than as segments.
   *
   * The floor is 4.5:1 rather than 3:1 because the dashed boundary is what 1.4.11 governs and
   * this is the **label**: 1.4.3 wants 4.5:1 for text, and on a control the text is the
   * identity. A reader who cannot read `1H` cannot choose it, and the dash says only that
   * something is unavailable, never which range.
   *
   * This used to add that `--fg-subtle` was deliberately not raised, and that half is now
   * wrong: the token has been raised to 3.36:1, above. It changes nothing here, which is the
   * point worth keeping. 3.36 is a floor for non-text and this is text, so the call-site fix
   * to `--fg-muted` was right on its own terms and stays. Two problems shared one symptom --
   * a token below every threshold, and a call site reaching for de-emphasis where it needed
   * a label -- and neither fix was ever going to be the other's.
   *
   * This therefore reads the **primitive** to find which token it really uses, the
   * `globals.css` trick applied to a component. Naming a token here would keep passing after
   * somebody changed the class.
   */
  const MODES = [
    [":root", "light"],
    ['[data-theme="dark"]', "dark"],
  ] as const;

  const primitive = readFileSync(
    new URL("../components/primitives/SegmentedControl.tsx", import.meta.url),
    "utf8",
  );

  /** The ink the unavailable branch paints its label in, read off the primitive. */
  const ink = (() => {
    const match = /"border-dashed text-(fg[\w-]*)"/.exec(primitive);
    if (match === null) {
      throw new Error(
        "SegmentedControl has no `border-dashed text-fg-*` unavailable branch any more, so " +
          "this test cannot find the token it uses and would otherwise pass having checked " +
          "nothing",
      );
    }
    return `--${match[1]}`;
  })();

  it.each(MODES)("clears 4.5:1 against the surface it sits on in %s mode", (selector) => {
    const tokens = block(selector);
    const ratio = contrast(tokens["--surface"], tokens[ink]);
    expect(
      ratio,
      `SegmentedControl paints an unavailable label in ${ink} (${tokens[ink]}), which is ` +
        `${ratio.toFixed(2)}:1 against --surface ${tokens["--surface"]}; WCAG 1.4.3 wants ` +
        "4.5:1 for text, and an unreadable segment was reported as a missing feature",
    ).toBeGreaterThanOrEqual(4.5);
  });

  it.each(MODES)("stays dimmer than an available segment in %s mode", (selector) => {
    // The boring half, and the half that stops the fix overshooting: an unavailable segment
    // must be legible and must not become indistinguishable from one that works, or the dash
    // is carrying the whole distinction alone.
    //
    // Scoped to the **unpressed** case, which is the only one this ink reaches. A pressed
    // segment is filled `--fg` whether or not it is available, per brief section 5, so an
    // unavailable range that is currently selected looks exactly like a working one and the
    // refusal is carried entirely by the sentence below the control. That is a real reading
    // rather than an oversight -- `page-portfolio.md` records it -- and saying so here stops
    // this assertion implying a property the pressed state does not have.
    const tokens = block(selector);
    expect(contrast(tokens["--surface"], tokens[ink])).toBeLessThan(
      contrast(tokens["--surface"], tokens["--fg"]),
    );
  });
});
