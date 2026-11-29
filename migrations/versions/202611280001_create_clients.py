"""create clients

Revision ID: 202611280001_create_clients
Revises:
Create Date: 2026-11-28

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "202611280001_create_clients"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None
    op.create_table(
        "clients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("email", sa.String(length=120), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        schema=_schema,
    )


def downgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None
    op.drop_table("clients", schema=_schema, if_exists=True)
