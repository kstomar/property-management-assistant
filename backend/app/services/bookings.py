from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Booking, FinancialEntry, HousekeepingTask, Property
from app.services.common import DomainError, audit
from app.services.guest_access import recheck_conversations

UNAVAILABLE = "Those dates overlap another booking or block"


def _update_turnover_task(session: Session, booking: Booking, previous: tuple[str, date] | None) -> None:
    """Follow a new status or checkout date only, so the owner's own changes to a clean are kept."""
    if previous == (booking.status, booking.check_out):
        return
    status_changed = previous is None or previous[0] != booking.status
    tasks = session.query(HousekeepingTask).filter_by(booking_id=booking.id)
    task = tasks.filter(HousekeepingTask.status.in_(("scheduled", "cancelled"))).first()
    if booking.status != "confirmed":
        if task:
            task.status = "cancelled"
    elif task:
        task.scheduled_for = booking.check_out
        if status_changed:
            task.status = "scheduled"
    elif status_changed and not tasks.first():
        property_record = session.get(Property, booking.property_id)
        session.add(
            HousekeepingTask(
                property_id=booking.property_id,
                booking_id=booking.id,
                title="Turnover clean",
                scheduled_for=booking.check_out,
                checklist=list(property_record.housekeeping_instructions),
            )
        )


def apply_side_effects(session: Session, booking: Booking, previous: tuple[str, date] | None) -> None:
    """Keep the turnover task, income entry and Google Calendar in step with a booking.

    previous holds the status and checkout date before the change, or None for a new booking.
    """
    booking.google_sync_pending = True
    _update_turnover_task(session, booking, previous)
    entry = session.query(FinancialEntry).filter_by(booking_id=booking.id).first()

    if booking.status != "confirmed":
        if entry:
            session.delete(entry)
        return

    if booking.total_amount is None:
        if entry:
            session.delete(entry)
    elif entry:
        entry.amount, entry.occurred_on = booking.total_amount, booking.check_in
    else:
        session.add(
            FinancialEntry(
                property_id=booking.property_id,
                booking_id=booking.id,
                kind="income",
                category="booking",
                amount=booking.total_amount,
                occurred_on=booking.check_in,
                description=f"Booking {booking.id} ({booking.source})",
            )
        )


def save_booking(session: Session, booking: Booking, **changes) -> Booking:
    """Write a booking. The database constraint, not a prior read, prevents double booking.

    Pass changes to an existing booking here instead of setting them first. Then a refused change is undone
    and the session stays usable.
    """
    previous = (booking.status, booking.check_out) if booking.id else None
    previous_guest_id = booking.guest_id
    if changes.get("check_out", booking.check_out) <= changes.get("check_in", booking.check_in):
        raise DomainError("Checkout must be after check-in")
    try:
        with session.begin_nested():
            for name, value in changes.items():
                setattr(booking, name, value)
            session.add(booking)
            session.flush()
    except IntegrityError as error:
        if "no_double_booking" in str(error.orig):
            raise DomainError(UNAVAILABLE, 409) from error
        raise
    apply_side_effects(session, booking, previous)
    if previous and booking.guest_id != previous_guest_id:
        recheck_conversations(session, booking)
    return booking


def create_booking(
    session: Session,
    property_record: Property,
    *,
    check_in: date,
    check_out: date,
    actor: str,
    guest_id: int | None = None,
    guests_count: int = 1,
    total_amount: Decimal | None = None,
    source: str = "manual",
    status: str = "confirmed",
    notes: str = "",
) -> Booking:
    """Create a booking. Call only from an owner action, never directly from an agent."""
    if guests_count > property_record.maximum_guests:
        raise DomainError(f"The property sleeps at most {property_record.maximum_guests} guests")
    booking = save_booking(
        session,
        Booking(
            property_id=property_record.id,
            guest_id=guest_id,
            check_in=check_in,
            check_out=check_out,
            guests_count=guests_count,
            total_amount=total_amount,
            source=source,
            status=status,
            notes=notes,
        ),
    )
    audit(session, actor, "booking.created", f"booking:{booking.id}", source=source, status=status)
    return booking


def mark_cancelled(session: Session, booking: Booking) -> None:
    previous = (booking.status, booking.check_out)
    booking.status = "cancelled"
    apply_side_effects(session, booking, previous)


def cancel_booking(session: Session, booking: Booking, actor: str) -> None:
    if booking.calendar_feed_id:
        raise DomainError("This booking comes from a synced calendar. Cancel it on that platform instead.")
    mark_cancelled(session, booking)
    audit(session, actor, "booking.cancelled", f"booking:{booking.id}")
