"""Ręczne przypisanie zadania: kolumna tasks.assigned_manually.

Znacznik mówi, że osobę w zadaniu ustawiono ręcznie („Biorę” albo przypisanie przez
admina), a nie wyliczono z szablonu serii. Edycja serii nie zmienia takiej osoby
w wystąpieniu (D-34). Istniejące zadania dostają wartość false.

Revision ID: b7d41e9c2a10
Revises: 6149f4a785f5
Create Date: 2026-12-06 10:00:00.000000

"""
import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = 'b7d41e9c2a10'
down_revision = '6149f4a785f5'
branch_labels = None
depends_on = None


def upgrade():
    # Wartość domyślna w bazie tylko na czas dodania kolumny do istniejących wierszy.
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('assigned_manually', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.alter_column('assigned_manually', server_default=None)


def downgrade():
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.drop_column('assigned_manually')
