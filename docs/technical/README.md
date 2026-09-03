# Technical documentation

Detail that a newcomer does not need and an engineer does. The root `README.md`
is the introduction; `ARCHITECTURE.md` is the design and the invariants. These
files hold what neither of those should carry.

| | |
|---|---|
| [status.md](status.md) | What runs today and what does not, per area, with the blocking reason named |
| [operations.md](operations.md) | Running the stack, configuration, backups, the walking-skeleton acceptance |
| [checks.md](checks.md) | The seventeen gates and what each one forbids |
| [layout.md](layout.md) | Annotated directory tree |
| [units.md](units.md) | What each review-gated unit built, found, and deliberately skipped |
| [dependencies.md](dependencies.md) | The reasoning behind each row of ARCHITECTURE's cross-block index |

Everything here is English and ASCII, enforced by `scripts/check_ascii_source.py`.
The rest of `docs/` is untracked working material and is not part of a clone.
