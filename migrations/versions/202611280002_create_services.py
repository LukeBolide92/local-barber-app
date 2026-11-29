"""create services

Revision ID: 202611280002_create_services
Revises: 202611280001_create_clients
Create Date: 2026-11-28

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "202611280002_create_services"
down_revision = "202611280001_create_clients"
branch_labels = None
depends_on = None


def upgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None
    op.create_table(
        "services",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("price", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema=_schema,
    )


def downgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None
    op.drop_table("services", schema=_schema, if_exists=True)
