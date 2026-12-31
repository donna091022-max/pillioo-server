from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.db.models.ticket import Ticket
from app.schemas.common import TicketStatus
from app.schemas.event import EventNormalized
from app.workflow.state import stage_for_status


def get_or_create_ticket_record(db: Session, event: EventNormalized) -> tuple[Ticket, bool]:
    existing = find_existing_ticket(db, event)
    if existing is not None:
        return existing, False

    ticket = Ticket(
        ticket_id=f"T-{uuid.uuid4().hex.upper()}",
        status=TicketStatus.CREATED.value,
        workflow_stage=stage_for_status(TicketStatus.CREATED).value,
        priority=None,
        event_type=event.event_type.value,
        drug_name=event.drug_name,
        ndc=event.ndc,
        lot=event.lot,
        classification=event.classification.value if event.classification else None,
        recall_number=event.recall_number,
        recall_number_is_fallback=event.recall_number_is_fallback,
        reason_for_recall=event.reason_for_recall,
        product_description=event.product_description,
        openfda_id=event.event_id if event.source == "openfda" else None,
        source=event.source, source_event_id=event.event_id, is_mock=event.is_mock,
        standard_code=event.standard_code, insurance_code=event.insurance_code,
        manufacturer=event.manufacturer,
        recall_order_date=event.recall_initiation_date if event.source == "mfds" else None,
        source_status=event.status,
    )
    db.add(ticket)
    db.flush()
    db.refresh(ticket)
    return ticket, True


def create_ticket_record(db: Session, event: EventNormalized) -> Ticket:
    ticket, _ = get_or_create_ticket_record(db, event)
    return ticket


def find_existing_ticket(db: Session, event: EventNormalized) -> Ticket | None:
    scope = [Ticket.source == event.source, Ticket.is_mock == event.is_mock,
             Ticket.event_type == event.event_type.value]
    identity = Ticket.source_event_id == event.event_id
    if event.source == "openfda":
        identity = identity | (Ticket.openfda_id == event.event_id)
    existing = db.query(Ticket).filter(*scope, identity).first()
    if existing is not None or not event.recall_number or event.recall_number_is_fallback:
        return existing
    filters = [*scope, Ticket.recall_number == event.recall_number]
    if event.source == "mfds":
        if not event.lot:
            return None
        filters.append(Ticket.lot == event.lot)
        if event.standard_code:
            filters.append(Ticket.standard_code == event.standard_code)
        elif event.insurance_code:
            filters.append(Ticket.insurance_code == event.insurance_code)
        else:
            return None
        return db.query(Ticket).filter(*filters).first()
    if event.ndc:
        filters.append(Ticket.ndc == event.ndc)
    if event.lot:
        filters.append(Ticket.lot == event.lot)
    return db.query(Ticket).filter(*filters).first()


def build_event_idempotency_key(event: EventNormalized) -> str:
    parts = [
        event.source if event.source != "openfda" else "",
        event.event_type.value,
        event.event_id,
        event.recall_number,
        event.ndc or "",
        event.lot or "",
    ]
    return "|".join(part for part in parts if part)
