"""
Event Router

FastAPI router for event intake endpoints.
Handles recall event upload and triggers normalization + dedup + ticket creation.
"""
from typing import Literal
from app.event.mfds_collector import fetch_mfds_pages
from app.event.mfds_normalizer import normalize_mfds
import hashlib
import json
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models.ticket import Ticket
from app.event.normalizer import normalize_event
from app.schemas.io import EventUploadRequest, EventUploadResponse, EventFeedItem, EventLatestResponse

from app.event.dedup import check_and_save_event, release_event
from app.orchestration.tickets import get_or_create_ticket_record
from app.event.collector import OPENFDA_RECALL_URL, OPENFDA_SHORTAGE_URL, periodic_collect
from app.workflow.state import can_rerun_workflow

router = APIRouter(prefix="/events", tags=["events"])

# 식별자가 없을 때 원본 데이터를 해싱하여 안정적인 고유 ID 생성
def generate_fallback_id(data: dict) -> str:
    # 딕셔너리 키를 정렬하여 항상 일정한 문자열이 나오도록 보장
    payload_str = json.dumps(data, sort_keys=True)
    hash_val = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()[:12]
    return f"FALLBACK-{hash_val}"

@router.post("/upload", response_model=EventUploadResponse)
async def upload_event(
    payload: EventUploadRequest,
    db: Session = Depends(get_db),
) -> EventUploadResponse:
    """
    샘플 recall 이벤트 JSON을 받아서 정규화, 중복 체크 후 티켓 생성.
    """
    try:

        # 1. 페이로드(입력값)를 딕셔너리로 변환
        raw_data = payload.model_dump(mode="json")
        
        # 1번 스키마와 2번 Normalizer 사이의 통역사 역할
        # 스키마를 통과한 소문자 class 데이터를 Normalizer가 좋아하는 FDA 원본 형식으로 바꿔줍니다.
        class_mapping = {
            "class_i": "Class I",
            "class_ii": "Class II",
            "class_iii": "Class III"
        }
        current_class = raw_data.get("classification")
        if current_class in class_mapping:
            raw_data["classification"] = class_mapping[current_class]

        # 통역된 데이터로 정규화 실행
        event = normalize_event(raw_data)

        # 2. 중복 체크
        dedup_result = check_and_save_event(event.event_id)
        if dedup_result.duplicated:
            raise HTTPException(
                status_code=409,
                detail={
                    "error_code": "DUPLICATE_EVENT",
                    "message": "Event already processed",
                    "detail": {"event_id": event.event_id}
                }
            )

        # 3. 티켓 생성 — Postgres에 영속화 (실패 시 원자성을 위해 rollback + release_event)
        try:
            # orchestration 파이프라인과 동일하게 실제 DB에 upsert 합니다.
            ticket, _created = get_or_create_ticket_record(db, event)
            db.commit()
        except Exception as e:
            db.rollback()
            release_event(event.event_id) # 중복 저장했던 기록 취소
            import traceback
            traceback.print_exc()  # <- 임시로 추가, 콘솔에 실제 에러 출력
            raise HTTPException(
                status_code=500,
                detail={
                    "error_code": "INTERNAL_SERVER_ERROR",
                    "message": "Failed to create ticket"
                }
            ) from e

        # 4. 피드백 반영: status 제거, duplicated 추가, ticket.id 문자열 추출
        return EventUploadResponse(
            event_id=event.event_id,
            duplicated=False,
            ticket_id=ticket.ticket_id if ticket else None
        )

    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/collect", summary="의약품 이벤트 수동 수집")
async def trigger_openfda_collection(db: Session = Depends(get_db),
                                     source: Literal["openfda", "mfds", "all"] = "openfda"):
    summary = {}
    if source in ("mfds", "all"):
        pages, warning = await fetch_mfds_pages()
        stats = collection_stats()
        stats.update(is_mock=pages[0].is_mock, warning=warning)
        for page in pages:
            save_page(db, page, "MFDS", stats)
        summary["mfds"] = stats
    if source != "mfds":
        pages = []
        await periodic_collect(pages=pages)
        for key in ("recalls", "shortages", "labels"):
            summary[key] = collection_stats()
        for page in pages:
            endpoint = page.url.split("?", 1)[0]
            key = {OPENFDA_RECALL_URL: "recalls", OPENFDA_SHORTAGE_URL: "shortages"}.get(endpoint, "labels")
            save_page(db, page, "openFDA", summary[key], create_tickets=key == "recalls")
        for key in ("recalls", "shortages", "labels"):
            if not summary[key]["snapshot_versions"]:
                summary[key].update(failed=1, warning="openFDA 조회 실패")
    return {"message": "수집 완료", "summary": summary}


def collection_stats():
    return dict(total_fetched=0, tickets_created=0, failed=0, snapshot_versions=[])


def save_page(db, page, name, stats, *, create_tickets=True):
    version = page.persist(db, name)
    stats["total_fetched"] += len(page.rows)
    for row in page.rows if create_tickets else ():
        try:
            with db.begin_nested():
                if name == "MFDS":
                    events = normalize_mfds(row, page.is_mock)
                else:
                    event = normalize_event(row)
                    if event.event_id == "UNKNOWN_ID":
                        event = event.model_copy(update={"event_id": generate_fallback_id(row)})
                    events = [event]
                count = 0
                for event in events:
                    ticket, created = get_or_create_ticket_record(db, event)
                    if created:
                        ticket.source_snapshot_id = version
                        count += 1
            stats["tickets_created"] += count
        except (ValueError, TypeError, KeyError, AttributeError, IntegrityError):
            stats["failed"] += 1
    db.commit()
    stats["snapshot_versions"].append(version)


@router.get("/latest")
async def get_latest_events(
    limit: int = 20,
    db: Session = Depends(get_db),
):
    """
    최근 수집된 이벤트 목록 조회.
    티켓 생성 시간 기준 최신순으로 반환.
    """

    total_ticket_count = db.query(Ticket).count()

    tickets = (
        db.query(Ticket)
        .order_by(Ticket.created_at.desc())
        .limit(limit)
        .all()
    )

    feed_items = []
    for ticket in tickets:
        # 1. 상태값을 문자열로 안전하게 추출
        status_val = ticket.status.value if hasattr(ticket.status, "value") else ticket.status
        
        # 2. 오케스트레이터의 공통 정책 함수를 그대로 재사용! (핵심)
        can_run = can_rerun_workflow(status_val)

        feed_items.append(
            EventFeedItem(
                event_id=ticket.source_event_id or ticket.openfda_id or f"fallback-{ticket.ticket_id}",
                source=ticket.source, is_mock=ticket.is_mock,
                is_duplicate=None, 
                product_description=ticket.product_description or ticket.drug_name,
                recall_reason=ticket.reason_for_recall,
                ticket_id=ticket.ticket_id,
                
                # 3. 계산된 값을 프론트엔드에 전달
                can_run=can_run,
                
                raw_event_data={
                    "drug_name": ticket.drug_name,
                    "ndc": ticket.ndc,
                    "classification": getattr(ticket.classification, "value", ticket.classification) if ticket.classification else None,
                    "event_type": getattr(ticket.event_type, "value", ticket.event_type) if ticket.event_type else None,
                    "status": status_val,
                    "workflow_stage": ticket.workflow_stage,
                },
                created_at=ticket.created_at
            )
        )

    return EventLatestResponse(events=feed_items, total_count=total_ticket_count)