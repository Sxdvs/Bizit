"""Add indexes for chat history, memberships, deals and provider lookups."""
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

INDEXES = (
    ('ix_messages_chat_created_id', 'messages', ['chat_id', 'created_at', 'id']),
    ('ix_chat_members_user_chat', 'chat_members', ['user_id', 'chat_id']),
    ('ix_deals_chat_id', 'deals', ['chat_id']),
    ('ix_users_role_id', 'users', ['role', 'id']),
)


def upgrade():
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns, if_not_exists=True)


def downgrade():
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
