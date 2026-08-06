"""012_seed -- app_user id=1.

Design doc: Block 02 section 14.

Single-user self-hosted, so app_user is one fixed row. The point of this seed
is to give the foreign keys something to reference, not to create an account:
the password is set by the login flow in Block 03/06, and what goes in here is
a placeholder hash that cannot match any input.

password_hash is '!' rather than an empty string: argon2's verify rejects '!'
outright, whereas an empty string hits undefined behaviour in some
implementations. A value that definitely fails beats a value that is merely
empty.

instrument and watchlist are deliberately not seeded. The T2 preset
(AAPL/AMZN/GOOGL/MSFT/NVDA/META/TSLA) and the T3 benchmarks
(SPY/QQQ/2800.HK/510300.SS) would each need an instrument_alias row carrying a
provider_symbol, and the providers' symbol formats are not settled until the
provider protocols are designed in Unit 4. Hardcoding them now would turn into
a data-fixing migration then.

ON CONFLICT DO NOTHING so a re-run does not blow up.

Revision ID: 012_seed
Revises: 011_portfolio_metric
"""

from __future__ import annotations

from alembic import op

revision = "012_seed"
down_revision = "011_portfolio_metric"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (1, 'dev@localhost', '!', 'USD', 'America/New_York')
        ON CONFLICT (id) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DELETE FROM app_user WHERE id = 1")
