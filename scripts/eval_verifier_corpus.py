"""Run numeric_verify over the labelled corpus and write or check a deterministic report.

Pure: no services, no network, no model. --check writes nothing and exits 1 when
any class catches less, or flags more, than the committed report.

Usage:
    uv run python scripts/eval_verifier_corpus.py \
        --baseline evals/reports/verifier_corpus.baseline.json
    uv run python scripts/eval_verifier_corpus.py --check evals/reports/verifier_corpus.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from evals import verifier_corpus as corpus  # noqa: E402

DEFAULT_PREFIX = REPO_ROOT / "evals" / "reports" / "verifier_corpus"


def _summary(report: dict) -> None:
    totals = report["totals"]
    for key, label in (("catch", "catch"), ("false_positive", "false positive")):
        cells = ", ".join(
            f"{group} {totals[key][group]['count']}/{totals[key][group]['n']} "
            f"({totals[key][group]['rate']})"
            for group in ("scale", "sign", "other", "all")
        )
        print(f"{label}: {cells}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", type=Path, default=corpus.CORPUS_DIR)
    parser.add_argument("--write", type=Path, default=DEFAULT_PREFIX, help="output path prefix")
    parser.add_argument("--title", default="numeric_verify corpus report")
    parser.add_argument("--baseline", type=Path, help="a report JSON to tabulate against")
    parser.add_argument("--check", type=Path, help="a committed report JSON; write nothing")
    args = parser.parse_args(argv)

    report = corpus.run(corpus.load(args.corpus))
    _summary(report)

    if args.check is not None:
        committed = json.loads(args.check.read_text(encoding="utf-8"))
        problems = corpus.regressions(report, committed)
        for problem in problems:
            print(f"REGRESSION {problem}")
        if problems:
            print(f"FAIL eval_verifier_corpus: {len(problems)} class(es) worse than "
                  f"{args.check.name}")
            return 1
        print(f"OK eval_verifier_corpus: no class worse than {args.check.name}")
        return 0

    baseline = None
    if args.baseline is not None:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    prefix: Path = args.write
    json_path = prefix.parent / f"{prefix.name}.json"
    md_path = prefix.parent / f"{prefix.name}.md"
    prefix.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(corpus.to_json(report), encoding="utf-8", newline="\n")
    md_path.write_text(
        corpus.to_markdown(report, args.title, baseline), encoding="utf-8", newline="\n"
    )
    print(f"wrote {md_path.name} and {json_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
