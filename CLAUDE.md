@ARCHITECTURE.md

This file exists so that a fresh clone loads the project's invariants
automatically. It deliberately holds no content of its own: `ARCHITECTURE.md`
is the tracked record of the invariants, the layering and the delivery plan,
and `README.md` covers setup, commands and the gates.

Everything under `docs/technical/` is tracked too and is deliberately **not**
imported here: `units.md` is what each unit built and found, read when a unit's
own findings matter, and `dependencies.md` is the rationale behind section 8's
index, read when a row says a change has a second place to check. Importing them
would put 42k tokens of history and rationale in front of every session, which is
what splitting them out of `ARCHITECTURE.md` was for. One import, on purpose.

The rest of `docs/` is local working notes -- `LESSONS.md`, `blocks/`,
`CLAUDE.zh.md` -- and so is `MEMORY.md`. They are not in
version control and are not present in a clone. Moving to another machine means
copying them by hand. To load the local notes as well, add a line importing
them to a personal, untracked file rather than to this one.

## Frontend

Design authority is `docs/blocks-frontend/FRONTEND_BRIEF.md`, then the page specs
beside it. A change that contradicts the brief changes the brief first. Those files
are untracked working notes, so the rules a clone must not break are restated in
`ARCHITECTURE.md` section 6 rather than only cited here.

- `frontend/lib/money.ts` is the only module allowed a JS number. No `parseFloat`,
  `Number()` or `toNumber()` elsewhere, including for bar widths, chart inputs and
  sort comparators. eslint and `scripts/check_frontend_money.py` both enforce it,
  the second in CI and in `check_all.py`; the scan reads comments too, so those
  literals cannot appear in a docstring either -- write `Number` for the global.
- No hex literals in components. All colour comes from `frontend/styles/tokens.css`
  by semantic name, and every component works in light and dark.
- The **red/green pair means gain and loss and may mean nothing else**. Freshness,
  verification and alert state separate by structure, ink weight or a text label,
  never by hue. Other hues may carry categorical identity -- and only from the
  validated eight-slot palette in `tokens.css` (`--cat-1..8`), which excludes the
  up/down pair. A ninth category is never a ninth colour; it folds into `other`.
- Status tokens are a closed set (`StatusToken.TokenKind`). Adding a data state
  means adding a member and a message key first. Never write a sentence inside a
  table cell, and never span columns.
- Missing, zero, unavailable and uncomputable are four different renderings. If you
  find yourself collapsing two of them, stop.
- An `as_of` over many prices is the oldest of them. A page may add what the span is,
  never a newer instant in its place, and only when the prices are of more than one
  kind -- `board.asOfMix`.
- An incomplete total is withheld, not partial -- and the weight column goes with it.
- Prose from `/v1/chat` is never streamed token by token and never typed out
  character by character.
- UI strings live in `frontend/messages/{en,zh}.json`, never inline. That directory
  is the one place non-ASCII belongs; everything else stays ASCII per
  `scripts/check_ascii_source.py`.

## Comments

Source says what it does. Why it is that way is `ARCHITECTURE.md` and
`docs/technical/`. **At most one why-line per docstring, under 100 characters.**

Per paragraph, first match wins:

| | The paragraph | Do |
|---|---|---|
| 1 | Is provenance for a literal here -- a measurement, the command that re-derives it, units | keep verbatim |
| 2 | Says nearly what `ARCHITECTURE.md` or a file under `docs/technical/` says | one line naming that heading |
| 3 | Narrates a past event -- a unit number, "used to", a symptom | delete; `docs/technical/units.md` is its tracked home |
| 4 | Is a counterfactual about code visible right here | one line |
| 5 | Says what it does, its arguments, its return, what it raises | keep, minus the rhetoric |
| 6 | Is a cross-reference, a `##` heading inside a docstring, or a restatement of the next line | delete |

A defect note earns its place only when it guards a specific expression **in the
same file**, and the line that survives names the consequence and the guard, never
the incident.

Two exceptions, both because something else reads the text.

**Anything `openapi.json` carries is API documentation**, so editing it is an API
change and needs `openapi.json` and `frontend/lib/api-types.ts` regenerated. That is
28 route docstrings under `app/api/v1/` **and 35 component-schema descriptions**, of
which 27 are response-model docstrings in `app/services/` -- so this constraint is not
confined to the API package -- and 8 are request-body docstrings in `app/api/v1/`
itself. `check_openapi_drift.py` without `--write` is what says whether a comment edit
touched one.

**Fourteen files in `scripts/` pass `description=__doc__`**, three as
`__doc__.splitlines()[0]`, so deleting one of those module docstrings makes `--help`
raise.
