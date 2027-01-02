import asyncio
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import HTTPException
from pypdf import PdfReader

from app.event import collector, mfds_collector
from app.event.router import collection_stats, save_page
from app.event.source_page import SourcePage
from app.report.return_payload import freeze_return, source_reference
from app.report.return_pdf import DISCLAIMER, return_pdf
from app.schemas.review import ApproveRequest


def test_openfda_response_bytes_and_public_url(monkeypatch):
    raw = b'{ "results" : [] }\n'

    async def get(self, url, params):
        return httpx.Response(200, content=raw, request=httpx.Request("GET", url, params=params))

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    pages = []
    asyncio.run(collector.periodic_collect(pages=pages))
    assert len(pages) == 3
    db = MagicMock()
    for page in pages:
        page.persist(db, "openFDA")
        record = db.add.call_args.args[0]
        assert record.payload == raw
        assert record.payload_sha256 == sha256(raw).hexdigest()
        assert record.fetched_at.tzinfo and not record.is_mock
        assert "api_key" not in record.source_url and "payload" not in record.public()


def test_mfds_missing_key_fails_closed(monkeypatch):
    monkeypatch.setattr(mfds_collector.settings, "MFDS_API_KEY", None)
    monkeypatch.setattr(mfds_collector.settings, "MFDS_MOCK_FALLBACK", False)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(mfds_collector.fetch_mfds_pages())
    assert exc.value.status_code == 502


def test_public_reference_uses_allowlist():
    page = SourcePage.from_response(mfds_collector.URL, {"pageNo": 2, "serviceKey": None},
                                    SimpleNamespace(content=b'{}'), [])
    assert page.url == mfds_collector.URL + "?pageNo=2"


def test_rescan_does_not_replace_first_version(monkeypatch):
    monkeypatch.setattr(mfds_collector.settings, "MFDS_API_KEY", None)
    monkeypatch.setattr(mfds_collector.settings, "MFDS_MOCK_FALLBACK", True)
    pages, _ = asyncio.run(mfds_collector.fetch_mfds_pages())
    page = pages[0]
    assert page.is_mock and page.url.startswith("mock://")
    ticket = SimpleNamespace(source_snapshot_id=12)
    monkeypatch.setattr("app.event.router.get_or_create_ticket_record", lambda *args: (ticket, False))
    stats = collection_stats()
    save_page(MagicMock(), page, "MFDS", stats)
    assert stats["total_fetched"] and not stats["failed"] and not stats["tickets_created"]
    assert ticket.source_snapshot_id == 12


def test_source_mismatch_blocked():
    with pytest.raises(HTTPException):
        source_reference(SimpleNamespace(source="mfds", is_mock=False,
                                         source_snapshot=SimpleNamespace(is_mock=True)))


@pytest.mark.parametrize("source,mock", [("MFDS", True), ("MFDS", False), ("openFDA", False)])
def test_frozen_footer_on_every_page(source, mock):
    db = MagicMock()
    page = SourcePage("mock://mfds/sample" if mock else "https://example.org", b'{ }', [], mock)
    page.persist(db, source)
    record = db.add.call_args.args[0]
    record.snapshot_version = 19
    ticket = SimpleNamespace(ticket_id="T-1", lot="L01", drug_name="가상정", source=source.lower(),
                             source_snapshot=record, is_mock=mock, event_type="recall",
                             reason_for_recall="표시 오류 " * 600)
    form = ApproveRequest(reviewer="검토자", return_request=dict(
        quantity=27, unit="정", pharmacy="가상약국", wholesaler="테스트"))
    frozen = freeze_return(ticket, form, datetime.now(timezone.utc))
    record.snapshot_version = 20
    pdf = PdfReader(BytesIO(return_pdf(frozen)))
    assert len(pdf.pages) > 1
    for sheet in pdf.pages:
        text = sheet.extract_text()
        assert all(x in text for x in (source, "v19", page.fetched_at.isoformat(), sha256(page.body).hexdigest()[:12]))
        assert ("MOCK" in text) == mock
        assert "".join(DISCLAIMER.split()) in "".join(text.split())
