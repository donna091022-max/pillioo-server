"""Run against an isolated, migrated pilot database. Never substitute fixtures."""
import hashlib
import json

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.models.source_snapshot import SourceSnapshot
from app.db.session import SessionLocal
from app.event.mfds_collector import unpack
from app.event.mfds_normalizer import normalize_mfds
from app.main import app
from app.orchestration.tickets import get_or_create_ticket_record


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    require((settings.MFDS_API_KEY or "").strip(), "MFDS_API_KEY 미설정. 수집을 실행하지 않았습니다.")
    require(not settings.MFDS_MOCK_FALLBACK, "MFDS_MOCK_FALLBACK=false 설정이 필요합니다.")
    with TestClient(app, raise_server_exceptions=False) as client:
        result = client.post("/events/collect?source=mfds")
        require(result.status_code == 200, f"수집 실패 HTTP {result.status_code}. 키와 DB 설정을 확인하세요.")
        stats = result.json()["summary"]["mfds"]
        require(not stats["is_mock"] and not stats["failed"], "목업 또는 파싱 실패 발생")
        require(stats["total_fetched"] > 0, "조회 0건. 적재와 중복 검증은 완료되지 않았습니다.")
        ids = set()
        with SessionLocal() as db:
            for version in stats["snapshot_versions"]:
                page = db.get(SourceSnapshot, version)
                require(page and not page.is_mock and page.source_name == "MFDS", "출처 불일치")
                require(hashlib.sha256(page.payload).hexdigest() == page.payload_sha256, "해시 불일치")
                for row in unpack(json.loads(page.payload))[0]:
                    for event in normalize_mfds(row):
                        ticket, created = get_or_create_ticket_record(db, event)
                        require(not created and not ticket.is_mock, "재처리 중 중복 제거 실패")
                        ids.add(ticket.ticket_id)
            db.rollback()  # Replaying the same records must not persist writes.
        require(ids, "조회할 실데이터 티켓이 없습니다.")
        ticket_id = sorted(ids)[0]
        detail = client.get(f"/tickets/{ticket_id}")
        require(detail.status_code == 200, "티켓 상세 조회 실패")
        data = detail.json()
        require(data["source"] == "mfds" and not data["is_mock"], "상세 출처 불일치")
        ref = data["source_snapshot"]
        require(ref and not ref["is_mock"] and ref["source_name"] == "MFDS", "원문 미연결. 신규 테스트 DB에서 확인하세요.")
        print(f"MFDS LIVE PASS · 조회 {stats['total_fetched']} · 신규 {stats['tickets_created']} · "
              f"재처리 신규 0 · 상세 {ticket_id} · v{ref['snapshot_version']} · {ref['payload_sha256'][:12]}")


if __name__ == "__main__":
    main()
