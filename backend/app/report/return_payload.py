from datetime import timezone
from fastapi import HTTPException


def recall_details(ticket):
    rows = (getattr(ticket, "inventory_result", None) or {}).get("matched_rows", [])
    quantity = sum(r["quantity"] for r in rows if ticket.lot and r.get("lot") == ticket.lot)
    return dict(source=getattr(ticket, "source", None) or "openfda",
                is_mock=bool(getattr(ticket, "is_mock", False)),
                standard_code=getattr(ticket, "standard_code", None),
                insurance_code=getattr(ticket, "insurance_code", None),
                manufacturer=getattr(ticket, "manufacturer", None),
                reason_for_recall=getattr(ticket, "reason_for_recall", None),
                inventory_quantity=quantity)


def source_reference(ticket):
    page = getattr(ticket, "source_snapshot", None)
    if page is None:
        return None
    if page.is_mock != ticket.is_mock or page.source_name.lower() != ticket.source:
        raise HTTPException(409, "티켓과 수집 원문 출처가 다릅니다.")
    return page.public()


def freeze_return(ticket, request, approved_at):
    details = recall_details(ticket)
    form = request.return_request
    if not form:
        return None
    if not ticket.lot or not ticket.reason_for_recall or ticket.event_type != "recall":
        raise HTTPException(422, "제조번호와 회수 사유가 있는 회수 티켓이 필요합니다.")
    return dict(**details, **form.model_dump(), drug_name=ticket.drug_name,
                source_snapshot=source_reference(ticket),
                lot=ticket.lot, ticket_id=ticket.ticket_id, approved_by=request.reviewer,
                approved_at=approved_at.replace(tzinfo=timezone.utc).isoformat())
