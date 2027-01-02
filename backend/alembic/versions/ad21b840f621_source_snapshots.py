"""Pin the response page that created each ticket. Never synthesize legacy data."""
import sqlalchemy as sa
from alembic import op

revision = "ad21b840f621"
down_revision = "ab109df01234"


def upgrade():
    op.create_table(
        "source_snapshots",
        sa.Column("snapshot_version", sa.Integer, primary_key=True),
        sa.Column("source_name", sa.String, nullable=False),
        sa.Column("source_url", sa.String, nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("is_mock", sa.Boolean, nullable=False),
        sa.Column("payload", sa.LargeBinary, nullable=False),
    )
    op.add_column("tickets", sa.Column("source_snapshot_id", sa.Integer))
    op.create_foreign_key("fk_ticket_source_snapshot", "tickets", "source_snapshots",
                          ["source_snapshot_id"], ["snapshot_version"])
    op.execute("""
        CREATE FUNCTION protect_source_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Source snapshots are immutable';
        END $$""")
    op.execute("""CREATE TRIGGER source_snapshot_immutable BEFORE UPDATE OR DELETE
        ON source_snapshots FOR EACH ROW EXECUTE FUNCTION protect_source_snapshot()""")
    op.execute("""CREATE TRIGGER ticket_source_immutable BEFORE UPDATE OF source_snapshot_id, source, is_mock
        ON tickets FOR EACH ROW WHEN (OLD.source_snapshot_id IS NOT NULL AND
        (OLD.source_snapshot_id IS DISTINCT FROM NEW.source_snapshot_id OR OLD.source <> NEW.source
         OR OLD.is_mock <> NEW.is_mock)) EXECUTE FUNCTION protect_source_snapshot()""")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT FROM source_snapshots) THEN
        RAISE EXCEPTION 'Refusing to discard collected source snapshots';
        END IF; END $$""")
    op.execute("DROP TRIGGER ticket_source_immutable ON tickets")
    op.drop_column("tickets", "source_snapshot_id")
    op.drop_table("source_snapshots")
    op.execute("DROP FUNCTION protect_source_snapshot()")
