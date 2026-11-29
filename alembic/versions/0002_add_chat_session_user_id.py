"""Adiciona coluna opcional user_id em chat_sessions para histórico por usuário.

Revision ID: 0002_add_chat_session_user_id
Revises: 0001_initial_schema
Create Date: 2026-11-28 11:40:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_add_chat_session_user_id"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS user_id VARCHAR(128)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chat_sessions_user_id ON chat_sessions (user_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chat_sessions_user_id")
    op.execute("ALTER TABLE chat_sessions DROP COLUMN IF EXISTS user_id")
