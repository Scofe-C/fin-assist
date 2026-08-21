"""Measure the rendered frontend: overlapping text, unreachable overflow, column fit.

A developer tool, and **deliberately not a gate**. It needs a browser binary and a
running stack, neither of which CI has, and it reports findings a person should read
rather than assertions a pipeline should enforce. The gate that came out of the same unit
is `frontend/tests/table-widths.test.ts`, which is pure arithmetic over the declared
column budget and needs nothing but node.

## Why this exists

`frontend/vitest.config.ts` refuses DOM testing on purpose -- no jsdom, no
testing-library, no component rendering -- so nothing in the repo could see a layout
defect. Unit 14's defect was a holdings table whose seven fixed `ch` allowances summed to
more than the container, which made `table-fixed` hand the unspecified symbol column
**zero** width and paint its content on top of the quantity column. Sixty-seven passing
tests could not see it, static reading did not catch it, and one measurement showed 24
overlapping text boxes at 1440px.

So the capability is the point: this reads geometry off a real browser and reports what is
actually on top of what.

## What it reports

`overlap`     pairs of text-bearing elements whose **line boxes** intersect. Two in-flow
              should never intersect, so any pair is a defect. Positioned elements are
              excluded, because overlap is what position exists for.
`unreachable` an element whose content is wider than its box while its own `overflow-x`
              is `visible` or `clip`. This is the half of a width defect that is worse
              than a collision: the figure exists, is off screen, and nothing scrolls to
              it. An element with `auto` or `scroll` is reported as `scrollable` instead,
              which is a design choice rather than a defect.
`columns`     the resolved `<col>` widths and each header and first-row cell's box, so a
              collapsed column shows up as a number rather than as a symptom.

## The hit mode

`--hit SELECTOR` asks where a click actually lands: `elementFromPoint` at 5%, 50% and
90% across each match's row, and the check is that it resolves to **that row's own
anchor**. Unit 17 did this by hand for the holdings table and nothing did it again, so
`/reports` shipped with `.row-link` on the `<tr>` instead of the anchor and no positioned
ancestor -- eight `::after` boxes the width of the viewport, over the whole page, none of
them a link. 87 probes missed and every one resolved to `TR`.

The assertion is deliberately about the anchor rather than the overlay:
`elementFromPoint` never returns a pseudo-element, so "did I hit the ::after" cannot be
asked here and would pass for the wrong reason. The `::after` position and used width are
printed beside a miss instead, which is where `1440px` gives the defect away.

A match that is not rendered at the width under test -- the mobile cards above 768 -- is
reported as **skipped** and not counted as passing.

## The fit mode

`--fit SELECTOR` answers "how narrow can this cell be before its content overflows", by
binary-searching a clone inside a single-column probe table. That is how a column
allowance gets set from a measurement instead of from arithmetic over the previous
allowance -- which is exactly how Unit 14's defect was introduced, by growing seven
numbers by 2ch each with nothing computing the sum.

Usage:

    uv run python scripts/measure_layout.py
    uv run python scripts/measure_layout.py --url http://127.0.0.1:3000/ --widths 1280,1440
    uv run python scripts/measure_layout.py --url http://127.0.0.1:3000/holdings --shots out/
    uv run python scripts/measure_layout.py --locale zh --theme dark
    uv run python scripts/measure_layout.py --cookie panel-chat=collapsed
    uv run python scripts/measure_layout.py --hit ".row-link"
    uv run python scripts/measure_layout.py --fit "table tbody td:first-child"
    uv run python scripts/measure_layout.py --fit "table tbody td" --nowrap
    uv run python scripts/measure_layout.py --shots out/          # a PNG per width

Exits non-zero when any overlap or unreachable overflow was found, so it is usable in a
shell loop while iterating. That is not the same as being a gate: nothing runs it for you,
and a red result here is a report to read rather than a build to fail.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

# Every width FRONTEND_BRIEF.md section 7 names a layout for, plus the ones measured
# broken. 1279 and 1280 are both here on purpose: the Ask rail appears at 1280, so the
# content container gets *narrower* as the viewport gets wider, and a table that fits at
# 1279 can collapse at 1280. A default list stepping in round hundreds would miss it.
DEFAULT_WIDTHS = (768, 900, 1024, 1279, 1280, 1440, 1600, 1920)

# Checked in order. The environment variable is first so a machine with Chrome somewhere
# else needs no edit here, and Edge is included because it is the same engine and is
# present on every Windows box -- this measures layout, not a vendor.
CHROME_ENV = "CHROME_PATH"
CHROME_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


def find_browser() -> str:
    """Locate a Chromium binary, or fail naming every path that was tried.

    Failing loudly matters more here than in the other developer tools, and it is a new
    failure mode for this directory: the other six fail on a missing credential or a
    stopped container, and this one fails on a missing *binary*. A silent skip would
    print "no overlaps found", which is the same class of lie as a green run of skips --
    the thing `check_all.py` prints SKIP distinctly in order to avoid.
    """
    override = os.environ.get(CHROME_ENV)
    if override:
        if Path(override).exists():
            return override
        raise SystemExit(f"{CHROME_ENV} is set to {override!r} and there is no file there.")
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    for name in ("chrome", "chromium", "google-chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    tried = "\n  ".join(CHROME_CANDIDATES)
    raise SystemExit(
        "No Chromium binary found. This tool drives a real browser over the DevTools\n"
        f"Protocol, so it needs one. Set {CHROME_ENV} to its full path, or install\n"
        f"Chrome. Paths tried:\n  {tried}"
    )


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


# --------------------------------------------------------------------------------------
# The in-page measurements, kept as JavaScript source rather than assembled in Python so
# that what runs in the browser is readable as one piece.
# --------------------------------------------------------------------------------------

GEOMETRY_JS = r"""
(() => {
  const label = (el) => {
    const cls = (el.className || "").toString().trim().split(/\s+/).slice(0, 2).join(".");
    const text = el.textContent.trim().replace(/\s+/g, " ").slice(0, 30);
    return el.tagName.toLowerCase() + (cls ? "." + cls : "") + ' "' + text + '"';
  };
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.left), y: Math.round(r.top),
             w: Math.round(r.width), h: Math.round(r.height) };
  };

  // Leaf text: an element carrying text with no child that also carries text. Anything
  // positioned is excluded -- overlap is what position exists for, and WeightBar's fill
  // is a legitimate instance of it.
  const leaves = [...document.querySelectorAll("body *")].filter((el) => {
    if (!el.textContent.trim()) return false;
    if ([...el.children].some((c) => c.textContent.trim())) return false;
    const s = getComputedStyle(el);
    return s.display !== "none" && s.visibility !== "hidden" && s.position === "static";
  });

  // What an ancestor clips away cannot paint over anything. `getClientRects()` reports
  // document coordinates and knows nothing about a scroll container, so a table scrolled
  // inside `overflow-x-auto` returns rects for cells that are not on screen -- and one of
  // them intersected a button in the Ask rail 200px to the right. Measured at 1024px,
  // where the shed tier genuinely does scroll by about a hundred pixels. So every rect is
  // clipped to the intersection of its clipping ancestors first, and anything left with no
  // area is dropped. `visible` does not clip, which keeps the overflow that this tool's
  // `unreachable` half exists to catch.
  const clipOf = (el) => {
    let r = { left: -Infinity, top: -Infinity, right: Infinity, bottom: Infinity };
    for (let p = el.parentElement; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.overflowX === "visible" && s.overflowY === "visible") continue;
      const pr = p.getBoundingClientRect();
      r = { left: Math.max(r.left, pr.left), top: Math.max(r.top, pr.top),
            right: Math.min(r.right, pr.right), bottom: Math.min(r.bottom, pr.bottom) };
    }
    return r;
  };
  const clipped = (el) => {
    const c = clipOf(el);
    const out = [];
    for (const r of el.getClientRects()) {
      const box = { left: Math.max(r.left, c.left), top: Math.max(r.top, c.top),
                    right: Math.min(r.right, c.right), bottom: Math.min(r.bottom, c.bottom) };
      if (box.right - box.left > 1 && box.bottom - box.top > 1) out.push(box);
    }
    return out;
  };

  // Per **line box**, not per element. An inline element that wraps has one bounding
  // rect covering every line it touches, including the empty space to the left of its
  // first fragment and to the right of its last -- so a wrapped `<span>` reports an
  // intersection with a sibling that is merely on the same line. Measured: a stale
  // holding's symbol cell reads `AAPL XNAS last minute bar simulated`, wraps onto two
  // lines, and produced twelve findings against a page a screenshot shows to be clean.
  // A tool that cries wolf is worse than no tool, because the next reader discounts the
  // real finding too.
  const rects = leaves.map(clipped);

  const overlap = [];
  for (let i = 0; i < leaves.length; i++) {
    for (let j = i + 1; j < leaves.length; j++) {
      const a = leaves[i], b = leaves[j];
      if (a.contains(b) || b.contains(a)) continue;
      let ox = 0, oy = 0;
      for (const ra of rects[i]) {
        for (const rb of rects[j]) {
          const x = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
          const y = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
          // A 1px tolerance: adjacent boxes on fractional layout positions can report a
          // hairline intersection no reader could see.
          if (x > 1 && y > 1 && x * y > ox * oy) { ox = x; oy = y; }
        }
      }
      if (ox > 1 && oy > 1) {
        overlap.push({ a: label(a), b: label(b),
                       overlapX: Math.round(ox), overlapY: Math.round(oy),
                       boxA: box(a), boxB: box(b) });
      }
    }
  }

  const unreachable = [], scrollable = [];
  for (const el of document.querySelectorAll("body *")) {
    const over = el.scrollWidth - el.clientWidth;
    if (over <= 1 || el.clientWidth === 0) continue;
    const how = getComputedStyle(el).overflowX;
    const entry = { el: label(el), clientWidth: el.clientWidth,
                    scrollWidth: el.scrollWidth, overflowX: how };
    (how === "visible" || how === "clip" ? unreachable : scrollable).push(entry);
  }

  const cellsOf = (tr) => (tr ? [...tr.children].map((c) => ({
    text: c.textContent.trim().replace(/\s+/g, " ").slice(0, 22),
    w: Math.round(c.getBoundingClientRect().width),
    scrollW: c.scrollWidth,
    clientW: c.clientWidth,
    overflows: c.scrollWidth > c.clientWidth + 1,
  })) : []);

  const tables = [...document.querySelectorAll("table")].map((t) => ({
    tableWidth: Math.round(t.getBoundingClientRect().width),
    containerWidth: Math.round(t.parentElement.getBoundingClientRect().width),
    layout: getComputedStyle(t).tableLayout,
    fontFamily: getComputedStyle(t).fontFamily.split(",")[0],
    fontSize: getComputedStyle(t).fontSize,
    cols: [...t.querySelectorAll("col")].map((c) =>
      Math.round(c.getBoundingClientRect().width)),
    headers: cellsOf(t.querySelector("thead tr")),
    firstRow: cellsOf(t.querySelector("tbody tr")),
  }));

  const frame = {};
  for (const sel of ["header", "main", "aside", "nav"]) {
    frame[sel] = [...document.querySelectorAll(sel)].map((el) => box(el));
  }
  frame.documentScrollWidth = document.documentElement.scrollWidth;
  frame.viewportWidth = document.documentElement.clientWidth;

  return JSON.stringify({ overlap, unreachable, scrollable, tables, frame });
})()
"""

# Where a click actually lands. `elementFromPoint` at three points across a row, which is
# what Unit 17 did by hand for the holdings table and what nothing has done since -- and
# `/reports` shipped a row whose hit area was an inert box over the whole page.
#
# The assertion is about the **anchor**, not the overlay: `elementFromPoint` never returns
# a pseudo-element, so asking "did I hit the ::after" cannot be answered here and would
# pass for the wrong reason. Asking "did I land on this row's own link" fails whenever the
# row-wide target is broken, whatever the cause. The `::after` used width is printed beside
# it as a diagnostic, because a box sized to the viewport is the shape of the defect.
HIT_JS = r"""
((selector) => {
  const targets = [...document.querySelectorAll(selector)];
  if (targets.length === 0) return JSON.stringify({ error: "no element matched " + selector });
  const rows = [];
  for (const target of targets) {
    const row = target.closest("tr, li") || target.parentElement;
    row.scrollIntoView({ block: "center" });
    const rect = row.getBoundingClientRect();
    // A match that is not rendered at this width -- the mobile cards above 768, say --
    // has a zero rect, and probing it lands wherever (0, 0) happens to be. Reported as
    // skipped rather than passed: a check that did not run must not read as one that did.
    if (rect.width === 0 || rect.height === 0) {
      rows.push({ row: row.tagName, href: null, rendered: false, probes: [] });
      continue;
    }
    const anchor = target.matches("a") ? target : row.querySelector("a");
    const want = anchor ? anchor.getAttribute("href") : null;
    const probes = [];
    for (const share of [0.05, 0.5, 0.9]) {
      const x = rect.left + rect.width * share;
      const y = rect.top + rect.height / 2;
      const hit = document.elementFromPoint(x, y);
      const link = hit ? hit.closest("a") : null;
      probes.push({
        at: Math.round(share * 100),
        tag: hit ? hit.tagName : "none",
        href: link ? link.getAttribute("href") : null,
        inRow: hit ? row.contains(hit) : false,
      });
    }
    const after = getComputedStyle(target, "::after");
    rows.push({
      row: row.tagName,
      href: want,
      afterPosition: after.position,
      afterWidth: after.width,
      probes,
    });
  }
  return JSON.stringify({ rows });
})
"""

# Binary search for the narrowest column that does not overflow. The clone goes into a
# one-column `table-fixed` probe, so the width set is the width the cell gets -- reading
# it off the live table cannot work, because the live column width is the thing under
# question and a zero-width cell reports its whole content as its scrollWidth regardless.
FIT_JS = r"""
((selector, nowrap) => {
  const targets = [...document.querySelectorAll(selector)];
  if (targets.length === 0) return JSON.stringify({ error: "no element matched " + selector });
  const source = targets[0].closest("table");
  const probe = document.createElement("table");
  probe.className = source ? source.className : "";
  probe.style.cssText = "position:absolute;left:-9999px;top:0;table-layout:fixed;";
  const cg = document.createElement("colgroup");
  const col = document.createElement("col");
  cg.appendChild(col);
  probe.appendChild(cg);
  const body = document.createElement("tbody");
  probe.appendChild(body);
  document.body.appendChild(probe);

  const fits = (cell, px) => {
    body.innerHTML = "";
    const tr = document.createElement("tr");
    const td = document.createElement(cell.tagName.toLowerCase() === "th" ? "th" : "td");
    td.className = cell.className;
    td.innerHTML = cell.innerHTML;
    // Two different questions, and a column allowance needs both answers. Wrapping
    // allowed gives the floor below which content is genuinely unreachable; wrapping
    // forbidden gives the width at which the cell reads as one line, which is what the
    // existing allowances were sized for and what a reader comparing a column expects.
    if (nowrap) td.style.whiteSpace = "nowrap";
    tr.appendChild(td);
    body.appendChild(tr);
    col.style.width = px + "px";
    probe.style.width = px + "px";
    return td.scrollWidth <= td.clientWidth + 0.5;
  };

  const out = targets.map((cell) => {
    let lo = 4, hi = 1200;
    if (!fits(cell, hi)) return { text: cell.textContent.trim().slice(0, 30), minPx: null };
    while (hi - lo > 1) {
      const mid = Math.floor((lo + hi) / 2);
      if (fits(cell, mid)) hi = mid; else lo = mid;
    }
    return { text: cell.textContent.trim().replace(/\s+/g, " ").slice(0, 30), minPx: hi };
  });
  probe.remove();

  // `ch` is resolved in the element's own font, and the colgroup is written in `ch`, so
  // report the ratio rather than leaving the caller to assume one.
  const ruler = document.createElement("div");
  ruler.className = source ? source.className : "";
  ruler.style.cssText = "position:absolute;left:-9999px;width:100ch;";
  document.body.appendChild(ruler);
  const chPx = ruler.getBoundingClientRect().width / 100;
  ruler.remove();
  return JSON.stringify({ cells: out, chPx });
})
"""


class Cdp:
    """The smallest DevTools Protocol client that does the job.

    `websockets` is already a runtime dependency -- the streamer speaks it to Binance and
    Finnhub -- so this adds nothing to the lockfile or the image.
    """

    def __init__(self, ws: object) -> None:
        self._ws = ws
        self._id = 0

    async def send(self, method: str, **params: object) -> dict:
        self._id += 1
        want = self._id
        await self._ws.send(json.dumps({"id": want, "method": method, "params": params}))
        while True:
            message = json.loads(await self._ws.recv())
            if message.get("id") != want:
                continue  # an event, or a reply we are no longer waiting on
            if "error" in message:
                raise RuntimeError(f"{method}: {message['error']}")
            return message.get("result", {})

    async def evaluate(self, expression: str, *args: object) -> object:
        call = expression
        if args:
            call = f"({expression}).apply(null, {json.dumps(args)})"
        result = await self.send("Runtime.evaluate", expression=call, returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"in-page error: {result['exceptionDetails']}")
        return json.loads(result["result"]["value"])


async def open_page(port: int) -> Cdp:
    from websockets.asyncio.client import connect

    for _ in range(50):
        try:
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1) as response:
                targets = json.load(response)
        except (URLError, OSError, TimeoutError):
            await asyncio.sleep(0.2)
            continue
        pages = [t for t in targets if t.get("type") == "page"]
        if pages:
            # max_size=None: a geometry dump over a full holdings table exceeds the
            # default 1MB frame limit, and that failure presents as a closed socket.
            ws = await connect(pages[0]["webSocketDebuggerUrl"], max_size=None)
            return Cdp(ws)
        await asyncio.sleep(0.2)
    raise SystemExit(f"Chrome never answered on port {port}.")


async def measure(args: argparse.Namespace) -> int:
    browser = find_browser()
    port = free_port()
    # Removed in the `finally` below. Chrome writes a full user-data directory here --
    # about 45MB per run -- and the first version of this tool never deleted it, which left
    # 103 of them and 4.6GB in the user's TEMP after five units of layout work. A developer
    # tool that grows the disk every time it runs is a tool people stop running.
    profile = tempfile.mkdtemp(prefix="measure-layout-")
    process = subprocess.Popen(
        [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    findings = 0
    try:
        page = await open_page(port)
        await page.send("Page.enable")
        await page.send("Network.enable")
        cookies = [("locale", args.locale), ("theme", args.theme)]
        for pair in args.cookie:
            name, _, value = pair.partition("=")
            cookies.append((name, value))
        for name, value in cookies:
            if value:
                await page.send("Network.setCookie", name=name, value=value, url=args.url)
        shots = Path(args.shots) if args.shots else None
        if shots:
            shots.mkdir(parents=True, exist_ok=True)

        for width in args.widths:
            await page.send(
                "Emulation.setDeviceMetricsOverride",
                width=width,
                height=args.height,
                deviceScaleFactor=1,
                mobile=False,
            )
            await page.send("Page.navigate", url=args.url)
            await asyncio.sleep(args.settle)

            if args.hit:
                probed = await page.evaluate(HIT_JS, args.hit)
                findings += report_hit(width, args.hit, probed)
                continue

            if args.fit:
                measured = await page.evaluate(FIT_JS, args.fit, args.nowrap)
                report_fit(width, args.fit, measured, args.nowrap)
                continue

            findings += report_one(width, await page.evaluate(GEOMETRY_JS), args.verbose)
            if shots:
                shot = await page.send("Page.captureScreenshot")
                target = shots / f"{width}.png"
                target.write_bytes(base64.b64decode(shot["data"]))
                print(f"  shot {target}")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        # After the wait, so Chrome has released its handles -- on Windows a directory with
        # an open handle cannot be removed at all, and deleting before the wait leaves the
        # profile behind on exactly the runs that were slow enough to matter.
        #
        # `ignore_errors` rather than a bare `rmtree`: a leftover lock loses a temporary
        # directory, which is a disk-space nuisance, while raising here would replace a
        # completed measurement report with a traceback about a cache. The measurement is
        # what the caller came for.
        shutil.rmtree(profile, ignore_errors=True)
    return findings


def report_hit(width: int, selector: str, report: dict) -> int:
    """One line per probe, and a count of the ones that did not reach the row's link.

    A failure is a point inside a row that resolves to something other than that row's
    own anchor. That is the whole claim `.row-link` makes, and the only way to check it
    is to ask the browser where a click goes.
    """
    print(f"\n=== hit {selector} at {width}px ===")
    if "error" in report:
        print("  " + str(report["error"]))
        return 0
    failures = 0
    skipped = 0
    for index, row in enumerate(report["rows"]):
        if not row.get("rendered", True):
            skipped += 1
            continue
        want = row["href"]
        misses = [p for p in row["probes"] if p["href"] != want or not p["inRow"]]
        failures += len(misses)
        mark = "ok  " if not misses else "MISS"
        reached = " ".join(f"{p['at']}%={p['tag']}" for p in row["probes"])
        print(f"  {mark} {row['row']}[{index}] -> {want}   {reached}")
        if misses:
            print(f"       ::after {row['afterPosition']} {row['afterWidth']}")
    probed = len(report["rows"]) - skipped
    if failures:
        print(f"  {failures} probe(s) did not reach the row's own link")
    else:
        print(f"  every probe reached its row's link ({probed} rows)")
    if skipped:
        print(f"  {skipped} match(es) are not rendered at this width and were NOT checked")
    return failures


def report_fit(width: int, selector: str, report: dict, nowrap: bool) -> None:
    how = "one line" if nowrap else "wrapping allowed"
    print(f"\n=== fit {selector} at {width}px ({how}) ===")
    if "error" in report:
        print("  " + str(report["error"]))
        return
    ch = report["chPx"]
    print(f"  1ch = {ch:.2f}px in the table's own font")
    worst = 0
    for cell in sorted(report["cells"], key=lambda c: -(c["minPx"] or 0)):
        px = cell["minPx"]
        shown = "  did not fit" if px is None else f"{px:>7}px"
        ratio = "" if px is None else f" = {px / ch:5.2f}ch"
        print(f"  {shown}{ratio}  {cell['text']}")
        worst = max(worst, px or 0)
    if worst:
        print(f"  -> floor {worst}px = {worst / ch:.2f}ch, take {math.ceil(worst / ch)}ch")


def report_one(width: int, report: dict, verbose: bool) -> int:
    overlap = report["overlap"]
    unreachable = report["unreachable"]
    frame = report["frame"]
    main = frame["main"][0]["w"] if frame["main"] else 0
    aside = frame["aside"][0]["w"] if frame["aside"] else 0
    verdict = "OK" if not overlap and not unreachable else "FAIL"
    print(
        f"\n=== {width}px  main={main} aside={aside} "
        f"doc={frame['documentScrollWidth']}/{frame['viewportWidth']}  [{verdict}]"
    )
    for table in report["tables"]:
        print(
            f"  table {table['tableWidth']}px in {table['containerWidth']}px "
            f"({table['layout']}, {table['fontFamily']} {table['fontSize']}) "
            f"cols={table['cols']}"
        )
        for cell in table["headers"] + table["firstRow"]:
            if cell["overflows"] or cell["w"] == 0:
                print(f"    column {cell['w']}px holds {cell['scrollW']}px: {cell['text']!r}")
    if overlap:
        print(f"  {len(overlap)} overlapping text pairs:")
        shown = overlap if verbose else overlap[:6]
        for pair in shown:
            print(f"    {pair['overlapX']}x{pair['overlapY']}px  {pair['a']}  OVER  {pair['b']}")
        if len(overlap) > len(shown):
            print(f"    ... and {len(overlap) - len(shown)} more (--verbose)")
    if unreachable:
        print(f"  {len(unreachable)} elements overflow with nothing to scroll:")
        for item in unreachable if verbose else unreachable[:6]:
            print(
                f"    {item['clientWidth']} holds {item['scrollWidth']} "
                f"(overflow-x: {item['overflowX']})  {item['el']}"
            )
    if report["scrollable"] and verbose:
        print(f"  {len(report['scrollable'])} scroll horizontally, which is by design:")
        for item in report["scrollable"]:
            print(f"    {item['clientWidth']} holds {item['scrollWidth']}  {item['el']}")
    return len(overlap) + len(unreachable)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:3000/")
    parser.add_argument(
        "--widths",
        default=",".join(str(w) for w in DEFAULT_WIDTHS),
        help="comma-separated viewport widths",
    )
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--locale", default=None, help="set the locale cookie, e.g. zh")
    parser.add_argument("--theme", default=None, help="set the theme cookie, e.g. dark")
    parser.add_argument(
        "--cookie",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help=(
            "set any other cookie, repeatable. The rail states are the ones worth "
            "measuring: --cookie panel-rail=collapsed --cookie panel-chat=collapsed, "
            "because either one changes the content container at a fixed viewport and the "
            "table's column tier is decided from the container"
        ),
    )
    parser.add_argument(
        "--hit",
        default=None,
        help="hit-test every match: does a click inside the row reach the row's own link",
    )
    parser.add_argument(
        "--fit",
        default=None,
        help="binary-search the narrowest width at which this selector stops overflowing",
    )
    parser.add_argument(
        "--nowrap",
        action="store_true",
        help="with --fit, forbid wrapping, so the answer is the one-line width",
    )
    parser.add_argument("--shots", default=None, help="directory to write one PNG per width")
    parser.add_argument(
        "--settle", type=float, default=3.0, help="seconds to wait after navigation"
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    args.widths = [int(w) for w in args.widths.split(",") if w.strip()]

    findings = asyncio.run(measure(args))
    if args.fit:
        return 0
    print()
    if args.hit:
        if findings:
            print(f"{findings} probe(s) landed somewhere other than the row's own link.")
            print("A row-wide hit area that does not reach its anchor is a row nobody can")
            print("open, whatever the accessible name says.")
            return 1
        print("Every probe reached its row's link at every width measured.")
        return 0
    if findings:
        print(f"{findings} findings, and every one is a defect: two in-flow boxes must")
        print("not intersect, and content overflowing with nothing to scroll cannot be")
        print("reached at all.")
        return 1
    print("No overlapping text and no unreachable overflow at any width measured.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
