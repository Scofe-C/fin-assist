import { defineConfig } from "vitest/config";

/**
 * Pure modules only. No jsdom, no testing-library, no component rendering.
 *
 * What is under test is the handful of functions whose bugs are silent: frame
 * parsing across chunk boundaries, freshness tiers, and money formatting -- the
 * last of which is the most invariant-critical file in the frontend and had no
 * test at all. A component test would need a DOM and would assert what a person
 * reviewing the page asserts better.
 */
export default defineConfig({
  test: {
    environment: "node",
    include: ["tests/**/*.test.ts"],
  },
});
