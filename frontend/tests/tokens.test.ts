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
    const aliases = [...bridge.matchAll(/--color-[a-z-]+:\s*([^;]+);/g)].map((m) => m[1].trim());
    expect(aliases.length).toBeGreaterThanOrEqual(13);
    for (const value of aliases) expect(value).toMatch(/^var\(--[a-z-]+\)$/);
  });
});
