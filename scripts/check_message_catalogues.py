"""The two UI message catalogues must be valid JSON with identical key sets.

`frontend/messages/` is the one directory `check_ascii_source.py` deliberately does
not scan, because it is where the Chinese copy lives. That exemption is what keeps
`frontend/app` ASCII by construction -- and it also means these two files have no
gate over them at all, which this closes.

The failure it catches is quiet in the worst way. `lib/i18n.catalogue()` spreads the
English catalogue *under* the target locale, so a key present in `en.json` and absent
from `zh.json` falls back to English: the Chinese page renders one English sentence,
nothing errors, no test fails, and whoever added the key was reading the English page
anyway. That is the same "a missing thing looks like a working thing" shape the rest
of this codebase spends its gates on, so it gets a gate too.

Two directions, both checked, because they are different mistakes: a key only in
`en.json` is an untranslated string, and a key only in `zh.json` is copy for a
component that no longer reads it -- dead weight that reads as coverage.

Placeholders are checked as well. `{n}` and `{count}` are interpolated by
`makeTranslate`, and a translation that renamed or dropped one renders the brace
sequence verbatim to the user -- `makeTranslate` leaves an unmatched `{name}` as
written rather than throwing, on purpose, so nothing else would notice.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MESSAGES = REPO_ROOT / "frontend" / "messages"
REFERENCE = "en"

PLACEHOLDER = re.compile(r"\{(\w+)\}")


def load(locale: str) -> dict[str, str] | None:
    path = MESSAGES / f"{locale}.json"
    if not path.exists():
        print(f"FAIL missing catalogue: {path.relative_to(REPO_ROOT)}")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"FAIL {path.relative_to(REPO_ROOT)} is not valid JSON: {exc}")
        return None
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        print(f"FAIL {path.relative_to(REPO_ROOT)} must be a flat object of strings")
        return None
    return data


def main() -> int:
    locales = sorted(p.stem for p in MESSAGES.glob("*.json"))
    if REFERENCE not in locales:
        print(f"FAIL no {REFERENCE}.json to compare against")
        return 1

    catalogues: dict[str, dict[str, str]] = {}
    for locale in locales:
        data = load(locale)
        if data is None:
            return 1
        catalogues[locale] = data

    reference = catalogues[REFERENCE]
    if not reference:
        # The boring half. Two empty catalogues have identical key sets and identical
        # placeholders, so every check below would pass having compared nothing.
        print(f"FAIL {REFERENCE}.json is empty")
        return 1

    failures = 0
    for locale, data in catalogues.items():
        if locale == REFERENCE:
            continue

        untranslated = sorted(set(reference) - set(data))
        orphaned = sorted(set(data) - set(reference))
        for key in untranslated:
            print(f"FAIL {key!r} is in {REFERENCE}.json and not in {locale}.json")
            failures += 1
        for key in orphaned:
            print(f"FAIL {key!r} is in {locale}.json and not in {REFERENCE}.json")
            failures += 1

        for key in sorted(set(reference) & set(data)):
            expected = set(PLACEHOLDER.findall(reference[key]))
            actual = set(PLACEHOLDER.findall(data[key]))
            if expected != actual:
                print(
                    f"FAIL {key!r} interpolates {sorted(expected)} in {REFERENCE}.json "
                    f"and {sorted(actual)} in {locale}.json"
                )
                failures += 1

    if failures:
        print(f"\n{failures} catalogue problem(s)")
        return 1

    others = [locale for locale in locales if locale != REFERENCE]
    print(f"OK {len(reference)} keys, matched across {', '.join([REFERENCE, *others])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
