from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app import schemas
from app.database import get_session
from app.models import Booking, CalendarFeed, Conversation, Guest, Property
from app.services import bookings
from app.services.availability import check_availability
from app.services.calendar_sync import UNCLEAR_SOURCES
from app.services.common import DomainError, audit, get_or_404, utc_now
from app.services.guest_access import contact_matches
from app.services.pricing import quote

router = APIRouter(tags=["bookings"])


class GuestOutput(schemas.Output):
    full_name: str
    email: str | None
    phone: str | None
    notes: str


class BookingOutput(schemas.Output):
    property_id: int
    guest_id: int | None
    guest: GuestOutput | None
    calendar_feed_id: int | None
    source: str
    status: str
    check_in: date
    check_out: date
    guests_count: int
    total_amount: Decimal | None
    notes: str
    checked_in_at: datetime | None
    checked_out_at: datetime | None


@router.get("/guests")
def list_guests(session: Session = Depends(get_session)):
    guests = session.query(Guest).order_by(Guest.full_name).limit(1000).all()
    return [
        GuestOutput.model_validate(guest).model_dump() | {"has_identity_document": guest.identity_document is not None}
        for guest in guests
    ]


@router.post("/guests", response_model=GuestOutput, status_code=201)
def create_guest(data: schemas.GuestInput, session: Session = Depends(get_session)):
    guest = Guest(**data.model_dump())
    session.add(guest)
    session.flush()
    audit(session, "owner", "guest.created", f"guest:{guest.id}")
    session.commit()
    return guest


@router.put("/guests/{guest_id}", response_model=GuestOutput)
def update_guest(guest_id: int, data: schemas.GuestInput, session: Session = Depends(get_session)):
    guest = get_or_404(session, Guest, guest_id)
    previous = {"whatsapp": guest.phone, "email": guest.email}
    for name, value in data.model_dump().items():
        setattr(guest, name, value)
    current = {"whatsapp": guest.phone, "email": guest.email}
    for conversation in session.query(Conversation).filter_by(guest_id=guest_id):
        channel = conversation.channel
        if previous.get(channel) != current.get(channel) and not contact_matches(conversation, guest):
            # The old number or address may belong to someone else now.
            conversation.guest_verified = False
    audit(session, "owner", "guest.updated", f"guest:{guest_id}")
    session.commit()
    return guest


@router.delete("/guests/{guest_id}", status_code=204)
def delete_guest(guest_id: int, session: Session = Depends(get_session)):
    guest = get_or_404(session, Guest, guest_id)
    session.query(Conversation).filter_by(guest_id=guest_id).update({"guest_verified": False})
    session.delete(guest)
    audit(session, "owner", "guest.deleted", f"guest:{guest_id}")
    session.commit()


@router.put("/guests/{guest_id}/identity", status_code=204)
def save_identity(guest_id: int, data: schemas.IdentityInput, session: Session = Depends(get_session)):
    get_or_404(session, Guest, guest_id).identity_document = data.identity_document or None
    audit(session, "owner", "guest.identity_saved", f"guest:{guest_id}")
    session.commit()


@router.post("/guests/{guest_id}/identity/reveal")
def reveal_identity(guest_id: int, session: Session = Depends(get_session)):
    guest = get_or_404(session, Guest, guest_id)
    audit(session, "owner", "guest.identity_viewed", f"guest:{guest_id}")
    session.commit()
    return {"identity_document": guest.identity_document}


@router.get("/bookings", response_model=list[BookingOutput])
def list_bookings(
    property_id: int, start: date | None = None, end: date | None = None, session: Session = Depends(get_session)
):
    query = session.query(Booking).options(joinedload(Booking.guest)).filter_by(property_id=property_id)
    if start:
        query = query.filter(Booking.check_out >= start)
    if end:
        query = query.filter(Booking.check_in < end)
    return query.order_by(Booking.check_in).limit(2000).all()


@router.get("/availability")
def availability(
    property_id: int, check_in: date, check_out: date, guests: int = 1, session: Session = Depends(get_session)
):
    record = get_or_404(session, Property, property_id)
    price = quote(record, check_in, check_out)
    result = check_availability(session, record, check_in, check_out, guests)
    return {
        "available": result.available,
        "reasons": result.reasons,
        "calendars_current": result.calendars_current,
        "nights": price.nights,
        "total": str(price.total),
        "currency": price.currency,
    }


@router.post("/bookings", response_model=BookingOutput, status_code=201)
def create_booking(data: schemas.BookingInput, session: Session = Depends(get_session)):
    record = get_or_404(session, Property, data.property_id)
    if data.guest_id:
        get_or_404(session, Guest, data.guest_id)
    booking = bookings.create_booking(session, record, actor="owner", **data.model_dump(exclude={"property_id"}))
    session.commit()
    return booking


def _check_new_type(session: Session, booking: Booking, status: str) -> None:
    """Some calendars label reservations and closed dates alike, so the owner can correct the type."""
    if status == "blocked":
        if booking.checked_in_at:
            raise DomainError("The guest has already checked in", 409)
        feed = session.get(CalendarFeed, booking.calendar_feed_id) if booking.calendar_feed_id else None
        if feed and feed.source not in UNCLEAR_SOURCES:
            raise DomainError("This calendar marks it as a reservation. Change it on that platform instead.", 409)


@router.patch("/bookings/{booking_id}", response_model=BookingOutput)
def update_booking(booking_id: int, data: schemas.BookingUpdate, session: Session = Depends(get_session)):
    booking = get_or_404(session, Booking, booking_id)
    changes = data.model_dump(exclude_unset=True)
    if booking.status == "cancelled":
        raise DomainError("A cancelled booking cannot be changed", 409)
    if booking.calendar_feed_id and {"check_in", "check_out"} & changes.keys():
        raise DomainError("These dates come from a synced calendar. Change them on that platform instead.", 409)
    required = {"status", "check_in", "check_out", "guests_count", "notes"}
    if any(name in required and value is None for name, value in changes.items()):
        raise DomainError("Type, dates, guest count and notes cannot be empty")
    if changes.get("guest_id"):
        get_or_404(session, Guest, changes["guest_id"])
    capacity = session.get(Property, booking.property_id).maximum_guests
    if changes.get("guests_count", 1) > capacity:
        raise DomainError(f"The property sleeps at most {capacity} guests")
    if changes.get("status", booking.status) != booking.status:
        _check_new_type(session, booking, changes["status"])
    bookings.save_booking(session, booking, **changes)
    audit(session, "owner", "booking.updated", f"booking:{booking_id}", fields=sorted(changes))
    session.commit()
    return booking


@router.post("/bookings/{booking_id}/cancel", response_model=BookingOutput)
def cancel_booking(booking_id: int, session: Session = Depends(get_session)):
    booking = get_or_404(session, Booking, booking_id)
    bookings.cancel_booking(session, booking, "owner")
    session.commit()
    return booking


def _confirmed_booking(session: Session, booking_id: int) -> Booking:
    booking = get_or_404(session, Booking, booking_id)
    if booking.status != "confirmed":
        raise DomainError("Only a confirmed booking can be checked in or out", 409)
    return booking


@router.post("/bookings/{booking_id}/check-in", response_model=BookingOutput)
def check_in(booking_id: int, session: Session = Depends(get_session)):
    booking = _confirmed_booking(session, booking_id)
    now = utc_now()
    if booking.checked_in_at:
        raise DomainError("The guest is already checked in", 409)
    if now.date() < booking.check_in - timedelta(days=1):
        raise DomainError("It is too early to check this guest in", 409)
    booking.checked_in_at = now
    audit(session, "owner", "booking.checked_in", f"booking:{booking_id}")
    session.commit()
    return booking


@router.post("/bookings/{booking_id}/check-out", response_model=BookingOutput)
def check_out(booking_id: int, session: Session = Depends(get_session)):
    """Record the departure. Access details stop being shared from this moment."""
    booking = _confirmed_booking(session, booking_id)
    if not booking.checked_in_at or booking.checked_out_at:
        raise DomainError("The guest is not checked in", 409)
    booking.checked_out_at = utc_now()
    audit(session, "owner", "booking.checked_out", f"booking:{booking_id}")
    session.commit()
    return booking
