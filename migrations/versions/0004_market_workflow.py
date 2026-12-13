"""Workflow inbox reputation site and settlement

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('provider_site_drafts',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('revision', sa.String(length=36), nullable=False),
    sa.Column('site_url', sa.String(length=2048), nullable=False),
    sa.Column('company', sa.String(length=160), nullable=True),
    sa.Column('logo', sa.LargeBinary(), nullable=True),
    sa.Column('expires', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id'), if_not_exists=True
    )
    op.create_table('inbox_notices',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('read_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'), if_not_exists=True
    )
    op.create_index(op.f('ix_inbox_notices_user_id'), 'inbox_notices', ['user_id'], unique=False, if_not_exists=True)
    op.create_table('deal_feedback',
    sa.Column('deal_id', sa.String(length=36), nullable=False),
    sa.Column('author_id', sa.String(length=36), nullable=False),
    sa.Column('subject_id', sa.String(length=36), nullable=False),
    sa.Column('subject_role', sa.String(length=20), nullable=False),
    sa.Column('score', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['deal_id'], ['deals.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['subject_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('deal_id', 'author_id'), if_not_exists=True
    )
    op.create_index(op.f('ix_deal_feedback_subject_id'), 'deal_feedback', ['subject_id'], unique=False, if_not_exists=True)
    op.create_table('pilot_settlements',
    sa.Column('deal_id', sa.String(length=36), nullable=False),
    sa.Column('terms_version', sa.Integer(), nullable=False),
    sa.Column('price_rub', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('checkout_url', sa.String(length=2048), nullable=True),
    sa.Column('payment_reference', sa.String(length=160), nullable=True),
    sa.ForeignKeyConstraint(['deal_id'], ['deals.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('deal_id'),
    sa.UniqueConstraint('payment_reference'), if_not_exists=True
    )
    op.create_table('settlement_events',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('deal_id', sa.String(length=36), nullable=False),
    sa.Column('terms_version', sa.Integer(), nullable=False),
    sa.Column('actor_id', sa.String(length=36), nullable=False),
    sa.Column('action', sa.String(length=24), nullable=False),
    sa.Column('reference', sa.String(length=160), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['deal_id'], ['deals.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('reference'), if_not_exists=True
    )
    op.create_index(op.f('ix_settlement_events_deal_id'), 'settlement_events', ['deal_id'], unique=False, if_not_exists=True)
    op.create_table('pilot_disputes',
    sa.Column('pilot_id', sa.String(length=36), nullable=False),
    sa.Column('opened_by', sa.String(length=36), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['opened_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['pilot_id'], ['pilots.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('pilot_id'), if_not_exists=True
    )


def downgrade():
    op.drop_table('pilot_disputes')
    op.drop_index(op.f('ix_settlement_events_deal_id'), table_name='settlement_events')
    op.drop_table('settlement_events')
    op.drop_table('pilot_settlements')
    op.drop_index(op.f('ix_deal_feedback_subject_id'), table_name='deal_feedback')
    op.drop_table('deal_feedback')
    op.drop_index(op.f('ix_inbox_notices_user_id'), table_name='inbox_notices')
    op.drop_table('inbox_notices')
    op.drop_table('provider_site_drafts')
