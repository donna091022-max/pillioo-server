from io import BytesIO
from types import SimpleNamespace
from datetime import datetime
import pytest
from fastapi import HTTPException
from pypdf import PdfReader
from app.review import router
from app.report.return_pdf import return_pdf
from app.report.return_payload import freeze_return
from app.schemas.review import ApproveRequest


@pytest.mark.parametrize("mock", [True, False])
def test_embedded_korean_and_frozen_quantity(mock):
    ticket = SimpleNamespace(ticket_id="T-1", lot="A-01", is_mock=mock, source="mfds",
                             drug_name="가상정", reason_for_recall="표시 오류", event_type="recall",
                             inventory_result={"matched_rows": [{"lot":"A-01","quantity":35}]})
    request = ApproveRequest(reviewer="홍길동", return_request=dict(
        quantity=30, pharmacy="예시약국", wholesaler="가상도매상", unit="정"))
    data = freeze_return(ticket, request, datetime(2026, 12, 31, 15, 5))
    ticket.lot = "CHANGED"
    page = PdfReader(BytesIO(return_pdf(data))).pages[0]
    text = page.extract_text()
    assert all(s in text for s in ["의약품 회수 반품 요청서", "홍길동", "30 정", "A-01",
                                   "표시 오류", "2027-01-01 00:05:00 KST"])
    assert ("테스트용" in text) == mock
    fonts = page["/Resources"]["/Font"]
    assert any("/FontFile2" in font.get_object().get("/FontDescriptor", {}).get_object()
               for font in fonts.values() if "/FontDescriptor" in font.get_object())


@pytest.mark.parametrize("status,version", [("REJECTED","final_v1"),("REVIEW_ROUTED","draft_v1"),
                                            ("APPROVED","draft_v2"),("APPROVED",None)])
def test_only_frozen_approval_downloadable(monkeypatch, status, version):
    monkeypatch.setattr(router, "get_ticket_by_public_id", lambda *a: SimpleNamespace(id=1,status=status))
    monkeypatch.setattr(router, "get_latest_report", lambda **kw: SimpleNamespace(version_tag=version,return_snapshot=None))
    with pytest.raises(HTTPException) as exc:
        router.download_return("T-1", object())
    assert exc.value.status_code == 409
