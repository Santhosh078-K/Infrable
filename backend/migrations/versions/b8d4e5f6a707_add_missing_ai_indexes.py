"""add missing indexes for ai command center foreign keys

Revision ID: b8d4e5f6a707
Revises: a7c3d4e5f606
Create Date: 2026-12-26 07:55:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = "b8d4e5f6a707"
down_revision: Union[str, Sequence[str], None] = "a7c3d4e5f606"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEXES = [
    ("ix_ai_sessions_agent_id", "ai_sessions", ["agent_id"]),
    ("ix_ai_sessions_provider_id", "ai_sessions", ["provider_id"]),
    ("ix_ai_sessions_host_id", "ai_sessions", ["host_id"]),
    ("ix_ai_tool_calls_message_id", "ai_tool_calls", ["message_id"]),
    ("ix_ai_approvals_requested_by_id", "ai_approvals", ["requested_by_id"]),
    ("ix_ai_usage_logs_session_id", "ai_usage_logs", ["session_id"]),
    ("ix_ai_usage_logs_user_id", "ai_usage_logs", ["user_id"]),
    ("ix_ai_usage_logs_provider_id", "ai_usage_logs", ["provider_id"]),
]


def upgrade() -> None:
    for idx_name, table_name, cols in _INDEXES:
        op.create_index(idx_name, table_name, cols, unique=False, if_not_exists=True)


def downgrade() -> None:
    for idx_name, table_name, _ in reversed(_INDEXES):
        op.drop_index(idx_name, table_name=table_name, if_exists=True)
