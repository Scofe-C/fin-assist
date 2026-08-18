/**
 * The two self-hosted faces.
 *
 * `next/font/local` rather than `public/fonts/`, and that is a Docker fact
 * rather than a preference: `frontend/Dockerfile`'s runtime stage copies
 * `.next/standalone` and `.next/static` only, and Next's standalone output does
 * not include `public/`. Committed fonts under `public/` therefore render
 * perfectly under `pnpm dev` and 404 in the container -- an assumption that holds
 * only on the author's machine, which is the failure class this project keeps
 * paying for. `next/font/local` emits to `.next/static/media/`, which that
 * Dockerfile already copies, so there is no Dockerfile change to forget.
 *
 * Self-hosted at all because the stack demonstrably runs with no network access,
 * and a UI whose type collapses offline contradicts that.
 *
 * Two weights only, 400 and 500. Hierarchy in an almost-achromatic UI comes from
 * the three-size span and from those two weights, so a third weight would blur
 * the one axis that is doing the work.
 *
 * `variable` returns a class name that DEFINES these properties, and it has to go
 * on `<html>`: `styles/tokens.css` reads them from `:root`, and a `var()` there
 * cannot see a property declared on `<body>`.
 */

import localFont from "next/font/local";

export const plexSans = localFont({
  src: [
    { path: "./fonts/ibm-plex-sans-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ibm-plex-sans-latin-500-normal.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-plex-sans",
  display: "swap",
  // The latin subsets carry no CJK, so a Chinese run falls through to whatever
  // the platform has. Declared rather than left implicit; `tokens.css` repeats
  // the same tail for the utilities.
  fallback: ["ui-sans-serif", "system-ui", "Noto Sans SC", "Microsoft YaHei", "sans-serif"],
});

export const plexMono = localFont({
  src: [
    { path: "./fonts/ibm-plex-mono-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ibm-plex-mono-latin-500-normal.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-plex-mono",
  display: "swap",
  fallback: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
});
