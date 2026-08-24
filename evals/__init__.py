"""Block 08's evaluation tiers. Not part of the product.

This package sits at the repo root rather than under `app/` for the same reason
Unit 31's skills had to sit *inside* it: the Dockerfile copies `app/`,
`migrations/`, `schemas/`, `fixtures/` and `alembic.ini` and nothing else. Skills
are read at runtime, so they had to be in that list; an eval never runs in a
container, so it must not be. An import-linter contract keeps the dependency
pointing one way -- `evals` may read `app`, and `app` may not read `evals`.

Regime 3 mode A lives in `harness.py` and `cases.py`. Modes and regimes that do
not exist yet are named in `docs/blocks/08-eval-cicd-release.md`; nothing here
pretends to cover them.
"""
