"""Pure functions, zero I/O.

Must not import store / providers / psycopg / redis -- enforced by
import-linter (see [tool.importlinter] in pyproject.toml).

Created empty in the very first commit so the gate had a target from the start
rather than being wired up after the fact. Populated as its consumers land:
money.py, ticks.py and staleness.py exist; the rest arrives with Block 03.
"""
