"""One-way sync of bookings to a Google Calendar shared with a service account."""

import base64
import json
import logging
import time
from urllib.parse import quote

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Booking, Property

TOKEN_URL = "https://oauth2.googleapis.com/token"
logger = logging.getLogger(__name__)
SCOPE = "https://www.googleapis.com/auth/calendar.events"


def _access_token(client: httpx.Client) -> str:
    account = json.loads(base64.b64decode(get_settings().google_service_account_base64))
    now = int(time.time())
    claims = {"iss": account["client_email"], "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + 3600}
    assertion = jwt.encode(claims, account["private_key"], algorithm="RS256")
    response = client.post(
        TOKEN_URL, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}
    )
    response.raise_for_status()
    return response.json()["access_token"]


def _events_url(calendar_id: str) -> str:
    return f"https://www.googleapis.com/calendar/v3/calendars/{quote(calendar_id, safe='')}/events"


def _event_id(booking_id: int) -> str:
    return f"pmabooking{booking_id}"  # Google allows only the characters a-v and 0-9.


def _remove(client: httpx.Client, headers: dict, calendar_id: str, booking_id: int) -> None:
    response = client.delete(f"{_events_url(calendar_id)}/{_event_id(booking_id)}", headers=headers)
    if response.status_code not in (404, 410):
        response.raise_for_status()


def _write(client: httpx.Client, headers: dict, calendar_id: str, event: dict) -> None:
    events = _events_url(calendar_id)
    response = client.put(f"{events}/{event['id']}", headers=headers, json=event)
    if response.status_code == 404:
        response = client.post(events, headers=headers, json=event)
    response.raise_for_status()


def _explain(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        if error.response.status_code in (403, 404):
            return "Google Calendar was not found. Check the calendar ID and that you shared it with the service account."
        return f"Google Calendar refused the update (status {error.response.status_code})"
    if isinstance(error, httpx.HTTPError):
        return "Google Calendar could not be reached"
    return "Google Calendar could not be updated. Check the service account key."


def _push(session: Session, client: httpx.Client, headers: dict, property_id: int, booking_id: int) -> str | None:
    """Send one booking as it is now. Return a warning if its event stays behind in a calendar we lost access to."""
    booking = session.get(Booking, booking_id, populate_existing=True)
    property_record = session.get(Property, property_id, populate_existing=True)
    calendar_id = property_record.google_calendar_id
    target = calendar_id if booking.status != "cancelled" else None
    # A cancelled booking whose calendar was never recorded can only be in the current one.
    holder = booking.google_event_calendar_id or (calendar_id if target is None else None)
    sent = {name: getattr(booking, name) for name in ("status", "check_in", "check_out", "source")}
    event = {
        "id": _event_id(booking_id),
        "status": "confirmed",
        "summary": f"{property_record.name}: {'blocked' if booking.status == 'blocked' else 'booked'} ({booking.source})",
        "start": {"date": booking.check_in.isoformat()},
        "end": {"date": booking.check_out.isoformat()},
    }
    session.commit()  # Do not keep a transaction open while waiting for Google.

    warning = None
    if holder and holder != target:
        try:
            _remove(client, headers, holder, booking_id)
        except httpx.HTTPStatusError as error:
            if error.response.status_code != 403:
                raise
            warning = "Old events could not be removed from the previous Google Calendar. Delete them there."
    if target:
        _write(client, headers, target, event)

    row = session.query(Booking).filter_by(id=booking_id)
    row.update({"google_event_calendar_id": target}, synchronize_session=False)
    # Keep the booking pending if it, or the property's calendar, changed while the event was being sent.
    same_calendar = select(Property.id).where(
        Property.id == property_id, Property.google_calendar_id.is_not_distinct_from(calendar_id)
    )
    row.filter_by(**sent).filter(same_calendar.exists()).update(
        {"google_sync_pending": False}, synchronize_session=False
    )
    session.commit()
    session.expire_all()  # The updates above went straight to the database.
    return warning


def _push_property(session: Session, client: httpx.Client, headers: dict, property_id: int) -> int:
    """Send one property's changes. Its problems are shown to the owner and do not affect other properties."""
    booking_ids = [
        identifier
        for (identifier,) in session.query(Booking.id)
        .filter(Booking.property_id == property_id, Booking.google_sync_pending)
        .order_by(Booking.check_in.desc())
        .limit(100)
    ]
    pushed, failures, problem = 0, 0, None
    for booking_id in booking_ids:
        try:
            problem = _push(session, client, headers, property_id, booking_id) or problem
            pushed += 1
        except Exception as error:
            session.rollback()
            logger.warning("Booking %s was not sent to Google Calendar: %s", booking_id, type(error).__name__)
            failures, problem = failures + 1, _explain(error)
            if failures == 3:  # The calendar itself is probably the problem. Try again next time.
                break
    _record_problem(session, [property_id], problem)
    return pushed


def _record_problem(session: Session, property_ids: list[int], problem: str | None) -> None:
    session.query(Property).filter(Property.id.in_(property_ids)).update(
        {"google_calendar_error": problem}, synchronize_session=False
    )
    session.commit()


def push_pending(session: Session, client: httpx.Client | None = None) -> int:
    if not get_settings().google_service_account_base64:
        return 0
    property_ids = [
        identifier
        for (identifier,) in session.query(Property.id)
        .join(Booking, Booking.property_id == Property.id)
        .filter(
            Booking.google_sync_pending,
            Property.google_calendar_id.isnot(None) | Booking.google_event_calendar_id.isnot(None),
        )
        .distinct()
        .order_by(Property.id)
    ]
    if not property_ids:
        return 0
    with client or httpx.Client(timeout=20) as active:
        try:
            headers = {"Authorization": f"Bearer {_access_token(active)}"}
        except Exception:
            _record_problem(session, property_ids, "Sign-in to Google failed. Check the service account key.")
            raise
        return sum(_push_property(session, active, headers, property_id) for property_id in property_ids)


def move_events(session: Session, property_id: int) -> None:
    """After a property gets a different calendar, send every booking there and clear out the old one."""
    session.query(Booking).filter(
        Booking.property_id == property_id,
        (Booking.status != "cancelled") | Booking.google_event_calendar_id.isnot(None),
    ).update({"google_sync_pending": True}, synchronize_session=False)
