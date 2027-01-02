"""One immutable version per successful response page, including empty pages."""
from datetime import timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, LargeBinary, String
from sqlalchemy.orm import deferred

from app.db.base import Base


class SourceSnapshot(Base):
    __tablename__ = "source_snapshots"

    snapshot_version = Column(Integer, primary_key=True)
    source_name = Column(String, nullable=False)
    source_url = Column(String, nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    is_mock = Column(Boolean, nullable=False)
    payload = deferred(Column(LargeBinary, nullable=False))

    def public(self):
        return dict(source_name=self.source_name, source_url=self.source_url,
                    fetched_at=self.fetched_at.astimezone(timezone.utc).isoformat(), payload_sha256=self.payload_sha256,
                    snapshot_version=self.snapshot_version, is_mock=self.is_mock)
