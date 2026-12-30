from datetime import date, datetime, timedelta
from typing import Any

import redis
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app import schemas
from app.agents.runner import ask_owner_assistant, draft_review_response
from app.config import get_settings
from app.database import get_session
from app.models import (
    ApprovalRequest,
    AuditLog,
    Booking,
    CalendarConflict,
    CalendarFeed,
    HousekeepingTask,
    InventoryItem,
    MaintenanceRequest,
    Property,
    Review,
)
from app.redis_client import HEARTBEAT_KEY, get_redis
from app.services import approvals
from app.services.common import get_or_404, local_today
from app.services.messaging import waiting_by_conversation
from app.services.reports import financial_report, occupancy_report

router = APIRouter(tags=["operations"])


class ApprovalOutput(schemas.Output):
    property_id: int
    conversation_id: int | None
    kind: str
    summary: str
    payload: dict[str, Any]
    status: str
    requested_by: str
    decided_at: datetime | None
    result: str


@router.get("/approvals", response_model=list[ApprovalOutput])
def list_approvals(property_id: int, session: Session = Depends(get_session)):
    query = session.query(ApprovalRequest).filter_by(property_id=property_id)
    return query.order_by(ApprovalRequest.id.desc()).limit(200).all()


@router.post("/approvals/{request_id}/decision", response_model=ApprovalOutput)
def decide_approval(request_id: int, data: schemas.DecisionInput, session: Session = Depends(get_session)):
    request = approvals.decide(session, request_id, data.approve)
    session.commit()
    return request


@router.post("/refund-requests", response_model=ApprovalOutput, status_code=201)
def request_refund(data: schemas.RefundInput, session: Session = Depends(get_session)):
    booking = get_or_404(session, Booking, data.booking_id)
    request = approvals.request_approval(
        session,
        property_id=booking.property_id,
        kind="refund",
        summary=f"Refund {data.amount} for booking {booking.id}: {data.reason}"[:1000],
        payload={"booking_id": booking.id, "amount": str(data.amount)},
        requested_by="owner",
    )
    session.commit()
    return request


@router.post("/assistant")
def assistant(data: schemas.AssistantInput, session: Session = Depends(get_session)):
    record = get_or_404(session, Property, data.property_id)
    state = ask_owner_assistant(session, record, data.body, data.history)
    session.commit()
    return {"agent": state["agent"], "reply": state["reply"]}


@router.post("/reviews/{review_id}/draft")
def draft_review(review_id: int, session: Session = Depends(get_session)):
    review = draft_review_response(session, get_or_404(session, Review, review_id))
    session.commit()
    return {"id": review.id, "response": review.response, "response_status": review.response_status}


@router.get("/reports/occupancy")
def occupancy(property_id: int, start: date, end: date, session: Session = Depends(get_session)):
    return occupancy_report(session, property_id, start, end)


@router.get("/reports/finances")
def finances(property_id: int, start: date, end: date, session: Session = Depends(get_session)):
    return financial_report(session, property_id, start, end)


@router.get("/audit-log")
def audit_log(session: Session = Depends(get_session)):
    rows = session.query(AuditLog).order_by(AuditLog.id.desc()).limit(200)
    return [
        {"id": r.id, "created_at": r.created_at, "actor": r.actor, "action": r.action, "entity": r.entity} for r in rows
    ]


def _worker_is_running() -> bool:
    try:
        return bool(get_redis().exists(HEARTBEAT_KEY))
    except redis.RedisError:
        return False


@router.get("/overview")
def overview(property_id: int, session: Session = Depends(get_session)):
    record = get_or_404(session, Property, property_id)
    today, settings = local_today(record), get_settings()

    def count(model, *conditions) -> int:
        return session.query(func.count(model.id)).filter(model.property_id == property_id, *conditions).scalar()

    stays = (
        session.query(Booking)
        .options(joinedload(Booking.guest))
        .filter(Booking.property_id == property_id, Booking.status == "confirmed", Booking.check_out >= today)
        .order_by(Booking.check_in)
        .limit(6)
        .all()
    )
    month_start = today.replace(day=1)
    month_end = (month_start + timedelta(days=32)).replace(day=1)
    waiting = waiting_by_conversation(session, property_id).values()
    next_month = occupancy_report(session, property_id, today, today + timedelta(days=30))
    is_open = (MaintenanceRequest.status != "resolved",)
    return {
        "today": today,
        "stays": [
            {
                "id": stay.id,
                "guest": stay.guest.full_name if stay.guest else "Guest details not provided",
                "check_in": stay.check_in,
                "check_out": stay.check_out,
                "source": stay.source,
                "guests_count": stay.guests_count,
                "checked_in": stay.checked_in_at is not None,
            }
            for stay in stays
        ],
        "attention": {
            "approvals": count(ApprovalRequest, ApprovalRequest.status == "pending"),
            "drafts": sum(item["drafts"] for item in waiting),
            "failed_messages": sum(item["failed"] for item in waiting),
            "unanswered": sum(item["unanswered"] for item in waiting),
            "conflicts": count(CalendarConflict),
            "urgent_maintenance": count(MaintenanceRequest, *is_open, MaintenanceRequest.priority == "urgent"),
            "maintenance": count(MaintenanceRequest, *is_open, MaintenanceRequest.priority != "urgent"),
            "low_stock": count(InventoryItem, InventoryItem.quantity <= InventoryItem.reorder_level),
            "housekeeping_today": count(
                HousekeepingTask,
                HousekeepingTask.scheduled_for <= today,
                HousekeepingTask.status.in_(("scheduled", "in_progress")),
            ),
            "calendar_errors": count(CalendarFeed, CalendarFeed.last_error.isnot(None)),
            "google_calendar_errors": int(record.google_calendar_error is not None),
        },
        "occupancy_next_30_days": next_month["occupancy_percent"],
        "month": financial_report(session, property_id, month_start, month_end),
        "connections": {
            "language_model": settings.llm_configured,
            "whatsapp": settings.whatsapp_configured,
            "email": settings.email_configured,
            "google_calendar": bool(settings.google_service_account_base64 and record.google_calendar_id),
            "background_worker": _worker_is_running(),
        },
    }
