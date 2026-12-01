"""Run numeric_verify over the labelled corpus and write a deterministic report.

Writes PREFIX.md and PREFIX.json. Pure: no services, no network, no model.

Usage:
    uv run python scripts/eval_verifier_corpus.py
    uv run python scripts/eval_verifier_corpus.py --write evals/reports/verifier_corpus.baseline
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from evals import verifier_corpus as corpus  # noqa: E402

DEFAULT_PREFIX = REPO_ROOT / "evals" / "reports" / "verifier_corpus"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", type=Path, default=corpus.CORPUS_DIR)
    parser.add_argument("--write", type=Path, default=DEFAULT_PREFIX, help="output path prefix")
    parser.add_argument("--title", default="numeric_verify corpus report")
    args = parser.parse_args(argv)

    report = corpus.run(corpus.load(args.corpus))
    prefix: Path = args.write
    json_path = prefix.parent / f"{prefix.name}.json"
    md_path = prefix.parent / f"{prefix.name}.md"
    prefix.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(corpus.to_json(report), encoding="utf-8", newline="\n")
    md_path.write_text(corpus.to_markdown(report, args.title), encoding="utf-8", newline="\n")

    totals = report["totals"]
    for key, label in (("catch", "catch"), ("false_positive", "false positive")):
        cells = ", ".join(
            f"{group} {totals[key][group]['count']}/{totals[key][group]['n']} "
            f"({totals[key][group]['rate']})"
            for group in ("scale", "sign", "other", "all")
        )
        print(f"{label}: {cells}")
    print(f"wrote {md_path.name} and {json_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
