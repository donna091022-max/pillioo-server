import asyncio
import httpx
import pytest
from app.event.mfds_collector import collect_mfds, settings, unpack
from app.event.mfds_normalizer import normalize_mfds
from app.inventory.mfds import match_mfds
from app.orchestration.tickets import find_existing_ticket
from app.db.models.ticket import Ticket
from app.schemas.event import EventNormalized


@pytest.fixture
def sample(monkeypatch):
    monkeypatch.setattr(settings, "MFDS_API_KEY", None)
    monkeypatch.setattr(settings, "MFDS_MOCK_FALLBACK", True)
    rows, mock, warning = asyncio.run(collect_mfds())
    assert mock and warning
    return rows[0]


def test_lot_split_and_inventory(sample):
    row = {**sample, "MNFCTUR_NO": "KR-TEST-01, KR-TEST-02, KR-TEST-01"}
    a, b = normalize_mfds(row, True)
    assert a.event_id != b.event_id and a.ndc is None
    assert a.standard_code == sample["STD_CD"]
    assert match_mfds(a)["matched_rows"][0]["quantity"] == 35
    assert not match_mfds(b)["matched"]
    live = next(normalize_mfds(sample))
    assert live.event_id != a.event_id and not match_mfds(live)["matched"]


def test_zero_results():
    assert unpack({"header": {"resultCode": "00"}, "body": {"totalCount": "0"}}) == ([], 0)


@pytest.mark.parametrize("failed", [True, False])
def test_service(monkeypatch, sample, failed):
    async def get(self, url, params):
        if failed:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(200, request=httpx.Request("GET", url), json={
            "header": {"resultCode": "00"}, "body": {"items": {"item": sample}, "totalCount": 1}})
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(settings, "MFDS_API_KEY", "test")
    rows, mock, warning = asyncio.run(collect_mfds())
    assert rows[0] == sample and mock == failed and bool(warning) == failed


def test_existing_id_short_circuits(sample):
    from unittest.mock import MagicMock
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = ticket = Ticket()
    assert find_existing_ticket(db, next(normalize_mfds(sample))) is ticket
    db.query.assert_called_once_with(Ticket)


def test_domestic_codes_preserve_zeros(sample):
    item = next(normalize_mfds({**sample, "STD_CD": "", "INSURANCE_CODE": "001234567"}))
    assert item.insurance_code == "001234567" and item.standard_code is None
    assert EventNormalized.model_validate(item.model_dump()) == item


def test_live_mfds_per_item_envelope():
    products = [{"PRDUCT": "품목 A"}, {"PRDUCT": "품목 B"}]
    response = {"header": {"resultCode": "00"},
                "body": {"items": [{"item": row} for row in products], "totalCount": 963}}
    assert unpack(response) == (products, 963)
