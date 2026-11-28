"""add guest accounts

Revision ID: 3c9e5b7a21d4
Revises: 0594fb97682d
Create Date: 2026-11-28 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3c9e5b7a21d4'
down_revision: Union[str, None] = '0594fb97682d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Additive only: existing rows become regular (non-guest) users.
    op.add_column('users', sa.Column('is_guest', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('users', sa.Column('guest_of_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_users_guest_of_id'), 'users', ['guest_of_id'], unique=False)
    op.create_foreign_key('fk_users_guest_of_id_users', 'users', 'users', ['guest_of_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint('fk_users_guest_of_id_users', 'users', type_='foreignkey')
    op.drop_index(op.f('ix_users_guest_of_id'), table_name='users')
    op.drop_column('users', 'guest_of_id')
    op.drop_column('users', 'is_guest')
