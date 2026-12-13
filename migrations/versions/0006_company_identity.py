"""Organisation data by user and role, including preview provenance."""
from alembic import op
import sqlalchemy as sa
revision='0006'
down_revision='0005'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('company_identities',sa.Column('user_id',sa.String(36),sa.ForeignKey('users.id',ondelete='CASCADE'),primary_key=True),sa.Column('role',sa.String(20),primary_key=True),sa.Column('details',sa.JSON(),nullable=False),sa.Column('sources',sa.JSON(),nullable=False),sa.Column('draft',sa.JSON(),nullable=False),sa.Column('draft_logo',sa.LargeBinary()),sa.Column('updated_at',sa.DateTime(),nullable=False))

def downgrade():
    op.drop_table('company_identities')
