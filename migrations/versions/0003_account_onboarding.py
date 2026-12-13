"""Store agreement acceptance and hashed one-time reset tickets."""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'agreement_acceptances',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('version', sa.String(64), primary_key=True),
        sa.Column('accepted_at', sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    op.create_table(
        'oauth_agreements',
        sa.Column('state_hash', sa.String(64), sa.ForeignKey('oauth_flows.state_hash', ondelete='CASCADE'), primary_key=True),
        sa.Column('version', sa.String(64), nullable=False),
        if_not_exists=True,
    )
    op.create_table(
        'password_resets',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('token_hash', sa.String(64), unique=True, nullable=False),
        sa.Column('sent_at', sa.DateTime(), nullable=False),
        sa.Column('expires', sa.DateTime(), nullable=False),
        if_not_exists=True,
    )


def downgrade():
    op.drop_table('password_resets')
    op.drop_table('oauth_agreements')
    op.drop_table('agreement_acceptances')
