from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import urlencode

from app.db.models.source_snapshot import SourceSnapshot


@dataclass(frozen=True)
class SourcePage:
    url: str
    body: bytes
    rows: list[dict]
    is_mock: bool = False
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @classmethod
    def from_response(cls, endpoint, params, response, rows):
        # Build a public reference from allowlisted parameters, never the request URL.
        safe = {k: v for k, v in params.items() if k in {"search", "limit", "pageNo", "numOfRows", "type"}}
        return cls(endpoint + "?" + urlencode(safe), response.content, rows)

    def persist(self, db, source_name):
        record = SourceSnapshot(
            source_name=source_name, source_url=self.url, fetched_at=self.fetched_at,
            payload=self.body, payload_sha256=sha256(self.body).hexdigest(), is_mock=self.is_mock,
        )
        db.add(record)
        db.flush()
        return record.snapshot_version
