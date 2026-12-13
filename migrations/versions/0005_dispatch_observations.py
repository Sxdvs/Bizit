"""Immutable point-in-time dispatch feedback."""
from alembic import op
import sqlalchemy as sa
revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('dispatch_observations', sa.Column('id',sa.String(100),primary_key=True),
        sa.Column('deal_id',sa.String(36),sa.ForeignKey('deals.id',ondelete='CASCADE'),nullable=False),
        sa.Column('kind',sa.String(24),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('learning_preview',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False),if_not_exists=True)
    op.create_index('ix_dispatch_observations_deal_id','dispatch_observations',['deal_id'],if_not_exists=True)

def downgrade():
    op.drop_table('dispatch_observations')
