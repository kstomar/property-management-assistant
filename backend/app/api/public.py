"""Endpoints that work without the owner's session. Each one has its own check."""

import hmac
import json

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_session
from app.integrations import whatsapp
from app.integrations.ical import export_calendar
from app.models import BLOCKING_STATUSES, Booking, Property
from app.redis_client import wake_worker
from app.services.common import DomainError, local_today
from app.services.inbound import receive_whatsapp

router = APIRouter()


@router.get("/health", tags=["health"])
def health(session: Session = Depends(get_session)):
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/webhooks/whatsapp", tags=["webhooks"])
def verify_whatsapp(request: Request):
    expected, parameters = get_settings().whatsapp_verify_token, request.query_params
    received = parameters.get("hub.verify_token", "")
    if not expected or not hmac.compare_digest(received.encode(), expected.encode()):
        raise DomainError("Verification failed", 403)
    return Response(parameters.get("hub.challenge", ""), media_type="text/plain")


@router.post("/webhooks/whatsapp", tags=["webhooks"])
async def receive_whatsapp_webhook(request: Request, session: Session = Depends(get_session)):
    body = await request.body()
    if not whatsapp.signature_is_valid(body, request.headers.get("x-hub-signature-256")):
        raise DomainError("Invalid signature", 403)

    def store() -> None:
        for incoming in whatsapp.parse_webhook(json.loads(body)):
            receive_whatsapp(session, incoming)
        wake_worker()

    await run_in_threadpool(store)
    return {"received": True}


@router.get("/calendar/{token}.ics", tags=["calendar"])
def calendar_export(token: str, exclude_feed: int | None = None, session: Session = Depends(get_session)):
    """Busy dates for other platforms. Use exclude_feed to avoid sending a platform its own bookings."""
    record = session.query(Property).filter_by(calendar_export_token=token).one_or_none()
    if record is None:
        raise DomainError("Calendar not found", 404)
    query = session.query(Booking).filter(
        Booking.property_id == record.id,
        Booking.status.in_(BLOCKING_STATUSES),
        Booking.check_out >= local_today(record),
    )
    if exclude_feed is not None:
        query = query.filter(Booking.calendar_feed_id.is_distinct_from(exclude_feed))
    return Response(export_calendar(record, query.order_by(Booking.check_in).all()), media_type="text/calendar")
