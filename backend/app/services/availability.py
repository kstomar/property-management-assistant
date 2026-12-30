from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import BLOCKING_STATUSES, Booking, CalendarConflict, Property
from app.services.common import MAXIMUM_NIGHTS, local_today, utc_now


@dataclass(frozen=True)
class Availability:
    available: bool
    reasons: list[str]
    calendars_current: bool
    last_synced_at: datetime | None


def check_availability(
    session: Session,
    property_record: Property,
    check_in: date,
    check_out: date,
    guests: int = 1,
    now: datetime | None = None,
) -> Availability:
    """The only source of availability in the application."""
    now = now or utc_now()
    reasons = []
    if check_out <= check_in:
        reasons.append("checkout must be after check-in")
    elif (check_out - check_in).days < property_record.minimum_nights:
        reasons.append(f"the minimum stay is {property_record.minimum_nights} nights")
    elif (check_out - check_in).days > MAXIMUM_NIGHTS:
        reasons.append(f"a stay can be at most {MAXIMUM_NIGHTS} nights")
    if check_in < local_today(property_record, now):
        reasons.append("the check-in date is in the past")
    if guests > property_record.maximum_guests:
        reasons.append(f"the property sleeps at most {property_record.maximum_guests} guests")

    for model in (Booking, CalendarConflict):
        query = session.query(model.id).filter(
            model.property_id == property_record.id, model.check_in < check_out, model.check_out > check_in
        )
        if model is Booking:
            query = query.filter(Booking.status.in_(BLOCKING_STATUSES))
        if query.first():
            reasons.append("those dates are not free")
            break

    feeds = [feed for feed in property_record.calendar_feeds if feed.is_active]
    oldest_allowed = now - timedelta(hours=get_settings().calendar_stale_hours)
    synced = [feed.last_synced_at for feed in feeds if feed.last_synced_at]
    current = len(synced) == len(feeds) and all(moment >= oldest_allowed for moment in synced)
    return Availability(not reasons, reasons, current, min(synced) if synced else None)
