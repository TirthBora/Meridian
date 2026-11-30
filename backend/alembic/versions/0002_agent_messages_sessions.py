"""agent messages, CLI session ids, step pids, reported cost

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29 20:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('agent_messages',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('task_id', sa.String(length=36), nullable=False),
    sa.Column('execution_id', sa.String(length=36), nullable=True),
    sa.Column('step_id', sa.String(length=36), nullable=True),
    sa.Column('sender', sa.String(length=32), nullable=False),
    sa.Column('recipient', sa.String(length=32), nullable=False),
    sa.Column('message_type', sa.String(length=32), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('related_files_json', sa.Text(), server_default='[]', nullable=False),
    sa.Column('status', sa.String(length=16), server_default='open', nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], name=op.f('fk_agent_messages_task_id_tasks'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['execution_id'], ['execution_runs.id'], name=op.f('fk_agent_messages_execution_id_execution_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['step_id'], ['execution_steps.id'], name=op.f('fk_agent_messages_step_id_execution_steps'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_messages'))
    )
    with op.batch_alter_table('agent_messages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_agent_messages_task_id'), ['task_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_messages_execution_id'), ['execution_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_messages_sender'), ['sender'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_messages_recipient'), ['recipient'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_messages_message_type'), ['message_type'], unique=False)
        batch_op.create_index(batch_op.f('ix_agent_messages_created_at'), ['created_at'], unique=False)

    with op.batch_alter_table('execution_steps', schema=None) as batch_op:
        batch_op.add_column(sa.Column('session_id', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('pid', sa.Integer(), nullable=True))

    with op.batch_alter_table('execution_runs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('parent_execution_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('permission_profile', sa.String(length=32), server_default='read_only', nullable=False))
        batch_op.add_column(sa.Column('sensitive_approved', sa.Boolean(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('approval_reasons_json', sa.Text(), server_default='[]', nullable=False))
        batch_op.add_column(sa.Column('approval_note', sa.Text(), nullable=True))

    with op.batch_alter_table('usage_records', schema=None) as batch_op:
        batch_op.add_column(sa.Column('reported_cost_usd', sa.Float(), nullable=True))

    # Claude Pro is billed by subscription. Earlier versions stored Claude Code's
    # API-list-price figure as "estimated" spend; keep the figure, stop counting it.
    op.execute(
        "UPDATE usage_records SET reported_cost_usd = estimated_cost_usd, estimated_cost_usd = 0, "
        "cost_basis = 'subscription' WHERE agent_id = 'claude' AND cost_basis = 'estimated'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE usage_records SET estimated_cost_usd = COALESCE(reported_cost_usd, 0), cost_basis = 'estimated' "
        "WHERE agent_id = 'claude' AND cost_basis = 'subscription'"
    )
    with op.batch_alter_table('usage_records', schema=None) as batch_op:
        batch_op.drop_column('reported_cost_usd')
    with op.batch_alter_table('execution_steps', schema=None) as batch_op:
        batch_op.drop_column('pid')
        batch_op.drop_column('session_id')
    with op.batch_alter_table('execution_runs', schema=None) as batch_op:
        batch_op.drop_column('parent_execution_id')
        batch_op.drop_column('approval_note')
        batch_op.drop_column('approval_reasons_json')
        batch_op.drop_column('sensitive_approved')
        batch_op.drop_column('permission_profile')
    with op.batch_alter_table('agent_messages', schema=None) as batch_op:
        for name in ('created_at', 'message_type', 'recipient', 'sender', 'execution_id', 'task_id'):
            batch_op.drop_index(batch_op.f(f'ix_agent_messages_{name}'))
    op.drop_table('agent_messages')
