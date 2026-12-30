import re
from collections.abc import Callable
from contextlib import suppress
from datetime import timedelta

from redis.exceptions import LockError
from sqlalchemy.orm import Session

from app.integrations.ical import CalendarEvent, fetch_calendar, parse_calendar
from app.models import BLOCKING_STATUSES, Booking, CalendarConflict, CalendarFeed, Property
from app.redis_client import get_redis
from app.services.bookings import mark_cancelled, save_booking
from app.services.common import DomainError, audit, local_today, utc_now

RESERVATION_LINK = re.compile(r"https://www\.airbnb\.[a-z.]+/hosting/reservations/details/\w+")


# Booking.com gives reservations and closed dates the same title, so the title alone cannot tell them apart.
UNCLEAR_SOURCES = ("booking_com",)


def _is_echo(session: Session, feed: CalendarFeed, event: CalendarEvent, ignore: Booking | None = None) -> bool:
    """True when a block only repeats bookings we already hold, as when a platform re-exports our feed."""
    if not event.is_block:
        return False
    query = session.query(Booking).filter(
        Booking.property_id == feed.property_id,
        Booking.status.in_(BLOCKING_STATUSES),
        Booking.check_in < event.check_out,
        Booking.check_out > event.check_in,
    )
    if ignore:
        query = query.filter(Booking.id != ignore.id)
    bookings = query.all()
    if feed.source in UNCLEAR_SOURCES and bookings:
        # This could be a real reservation, so ignore it only when the dates match ours exactly.
        ours = min(booking.check_in for booking in bookings), max(booking.check_out for booking in bookings)
        if ours != (event.check_in, event.check_out):
            return False
    nights = [event.check_in + timedelta(days=offset) for offset in range((event.check_out - event.check_in).days)]
    return all(any(booking.check_in <= night < booking.check_out for booking in bookings) for night in nights)


def _import_event(session: Session, feed: CalendarFeed, event: CalendarEvent, booking: Booking | None) -> bool:
    """Create or update one booking. Return False when it overlaps another booking."""
    unclear = event.is_block and feed.source in UNCLEAR_SOURCES
    status = "blocked" if event.is_block and not unclear else "confirmed"
    if booking and booking.status in BLOCKING_STATUSES and (unclear or booking.status == "confirmed"):
        status = booking.status  # The owner may have corrected the type.
    if booking and (booking.check_in, booking.check_out, booking.status) == (event.check_in, event.check_out, status):
        return True
    dates = {"check_in": event.check_in, "check_out": event.check_out, "status": status}
    if booking is None:
        link = RESERVATION_LINK.search(event.description)
        booking = Booking(
            property_id=feed.property_id,
            calendar_feed_id=feed.id,
            external_uid=event.uid,
            source=feed.source,
            notes=link.group(0) if link else event.summary[:200],
            **dates,
        )
        dates = {}
    try:
        save_booking(session, booking, **dates)
    except DomainError:
        return False
    return True


def _known_bookings(session: Session, feed: CalendarFeed, uids: set[str]) -> dict[str, Booking]:
    """Bookings from this calendar, including those left behind when the same calendar was disconnected."""
    known = {booking.external_uid: booking for booking in session.query(Booking).filter_by(calendar_feed_id=feed.id)}
    left_behind = (
        session.query(Booking)
        .filter(
            Booking.property_id == feed.property_id,
            Booking.calendar_feed_id.is_(None),
            Booking.external_uid.in_(uids - known.keys()),
        )
        .order_by(Booking.status != "cancelled", Booking.id)  # An active booking comes last and wins.
    )
    adopted = {booking.external_uid: booking for booking in left_behind}
    for booking in adopted.values():
        booking.calendar_feed_id = feed.id
    return known | adopted


def sync_feed(
    session: Session, feed: CalendarFeed, fetch: Callable[[str], str] = fetch_calendar, wait_seconds: float = 20
) -> dict[str, int]:
    """Import one calendar. Only one import of a calendar runs at a time."""
    lock = get_redis().lock(f"calendar-sync:{feed.id}", timeout=300)
    if not lock.acquire(blocking_timeout=wait_seconds):
        raise DomainError("This calendar is already syncing. Try again in a minute.", 409)
    try:
        return _sync(session, feed, fetch)
    finally:
        with suppress(LockError):  # The lock expires by itself if the import took too long.
            lock.release()


def _sync(session: Session, feed: CalendarFeed, fetch: Callable[[str], str]) -> dict[str, int]:
    """A failed download or parse changes no bookings."""
    property_record = session.get(Property, feed.property_id)
    try:
        events = {event.uid: event for event in parse_calendar(fetch(feed.url), property_record.timezone)}
    except Exception as error:
        feed.last_error = error.message if isinstance(error, DomainError) else "The calendar could not be read"
        audit(session, "system", "calendar.sync_failed", f"calendar_feed:{feed.id}", error=feed.last_error)
        session.commit()
        return {"imported": 0, "cancelled": 0, "conflicts": 0}

    today = local_today(property_record)
    known = _known_bookings(session, feed, set(events))
    cancelled = 0
    for uid, booking in known.items():
        if uid not in events and booking.check_out > today and booking.status != "cancelled":
            mark_cancelled(session, booking)
            cancelled += 1
    session.flush()

    # A stay that was shortened to end today is still in the calendar, so it takes its new dates.
    current = [
        event
        for uid, event in events.items()
        if event.check_out > today or (uid in known and known[uid].check_out > today)
    ]
    conflicts = {
        conflict.external_uid: conflict
        for conflict in session.query(CalendarConflict).filter_by(calendar_feed_id=feed.id)
    }
    refused = [event for event in current if not _import_event(session, feed, event, known.get(event.uid))]
    # Try again: another reservation in the same calendar may have moved away in the meantime.
    refused = [event for event in refused if not _import_event(session, feed, event, known.get(event.uid))]
    open_conflicts = set()
    for event in refused:
        booking = known.get(event.uid)
        if booking is None or booking.status != "confirmed":
            if _is_echo(session, feed, event, ignore=booking):
                if booking and booking.status != "cancelled":
                    mark_cancelled(session, booking)
                    cancelled += 1
                continue
            if _is_echo(session, feed, event):
                continue
        open_conflicts.add(event.uid)
        conflict = conflicts.get(event.uid) or CalendarConflict(
            property_id=feed.property_id, calendar_feed_id=feed.id, external_uid=event.uid
        )
        conflict.check_in, conflict.check_out = event.check_in, event.check_out
        conflict.detail = f"{event.summary or 'Reservation'} from {feed.name} overlaps an existing booking"
        session.add(conflict)
    for uid, conflict in conflicts.items():
        if uid not in open_conflicts:
            session.delete(conflict)

    feed.last_synced_at, feed.last_error = utc_now(), None
    result = {"imported": len(current) - len(open_conflicts), "cancelled": cancelled, "conflicts": len(open_conflicts)}
    audit(session, "system", "calendar.synced", f"calendar_feed:{feed.id}", **result)
    session.commit()
    return result
