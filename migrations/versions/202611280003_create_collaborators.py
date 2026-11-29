"""create collaborators

Revision ID: 202611280003_create_collaborators
Revises: 202611280002_create_services
Create Date: 2026-11-28

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "202611280003_create_collaborators"
down_revision = "202611280002_create_services"
branch_labels = None
depends_on = None


def upgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None
    op.create_table(
        "collaborators",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("availability", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("work_days", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        schema=_schema,
    )


def downgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None
    op.drop_table("collaborators", schema=_schema, if_exists=True)
