"""create appointments

Revision ID: 202611280004_create_appointments
Revises: 202611280003_create_collaborators
Create Date: 2026-11-28

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "202611280004_create_appointments"
down_revision = "202611280003_create_collaborator"
branch_labels = None
depends_on = None


def upgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None

    def _fk_ref(table: str) -> str:
        # Su SQLite non esiste lo schema "barber_app": il riferimento
        # deve essere il nome della tabella (es. "clients.id").
        return f"{_schema}.{table}" if _schema is not None else table

    op.create_table(
        "appointments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=False),
        sa.Column("collaborator_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("time", sa.Time(), nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("payment_status", sa.String(length=10), nullable=False),
        sa.Column("amount_paid", sa.Float(), nullable=True),
        sa.Column("payment_datetime", sa.DateTime(), nullable=True),
        sa.Column("payment_method", sa.String(length=50), nullable=True),
        sa.Column("price", sa.Float(), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["client_id"], [_fk_ref("clients.id")]),
        sa.ForeignKeyConstraint(["service_id"], [_fk_ref("services.id")]),
        sa.ForeignKeyConstraint(["collaborator_id"], [_fk_ref("collaborators.id")]),
        sa.PrimaryKeyConstraint("id"),
        schema=_schema,
    )


def downgrade():
    _schema = "barber_app" if op.get_context().dialect.name == "postgresql" else None
    op.drop_table("appointments", schema=_schema, if_exists=True)
