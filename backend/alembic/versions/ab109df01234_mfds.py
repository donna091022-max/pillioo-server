"""Source-aware recall identity and frozen returns."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision = "ab109df01234"
down_revision = "f3a1c9d84b02"
fields = ("source_event_id", "standard_code", "insurance_code", "manufacturer")


def upgrade():
    op.add_column("tickets", sa.Column("source", sa.String, nullable=False, server_default="openfda"))
    op.add_column("tickets", sa.Column("is_mock", sa.Boolean, nullable=False, server_default="false"))
    for name in fields:
        op.add_column("tickets", sa.Column(name, sa.String))
    op.add_column("tickets", sa.Column("recall_order_date", sa.Date))
    op.execute("UPDATE tickets SET source_event_id = openfda_id")
    op.alter_column("tickets", "ndc", nullable=True)
    op.create_unique_constraint("uq_source_event", "tickets", ["source", "source_event_id"])
    for code in ("standard_code", "insurance_code"):
        op.create_index("ix_source_" + code, "tickets", ["source", code, "lot"])
    op.add_column("report_versions", sa.Column("return_snapshot", JSONB))


def downgrade():
    if op.get_bind().scalar(sa.text("""SELECT EXISTS(SELECT FROM tickets WHERE source <> 'openfda'
        OR ndc IS NULL OR is_mock OR standard_code IS NOT NULL OR insurance_code IS NOT NULL
        OR manufacturer IS NOT NULL OR recall_order_date IS NOT NULL)
        OR EXISTS(SELECT FROM report_versions WHERE return_snapshot IS NOT NULL)""")):
        raise RuntimeError("Archive MFDS / return data before downgrade")
    op.drop_column("report_versions", "return_snapshot")
    op.alter_column("tickets", "ndc", nullable=False)
    op.drop_constraint("uq_source_event", "tickets", type_="unique")
    for name in (*fields, "source", "is_mock", "recall_order_date"):
        op.drop_column("tickets", name)
