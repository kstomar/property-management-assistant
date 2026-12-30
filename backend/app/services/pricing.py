from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby

from sqlalchemy.orm import Session

from app.models import BLOCKING_STATUSES, Booking, Property
from app.services.common import MAXIMUM_NIGHTS, DomainError, local_today


CENTS = Decimal("0.01")


@dataclass(frozen=True)
class Quote:
    nights: int
    nightly_prices: list[tuple[date, Decimal]]
    accommodation: Decimal
    cleaning_fee: Decimal
    total: Decimal
    currency: str


def nightly_price(property_record: Property, night: date) -> Decimal:
    matches = [rule for rule in property_record.price_rules if rule.start_date <= night <= rule.end_date]
    return max(matches, key=lambda rule: rule.id).nightly_price if matches else property_record.base_nightly_price


def quote(property_record: Property, check_in: date, check_out: date) -> Quote:
    """Price a stay using only owner-approved prices."""
    nights = (check_out - check_in).days
    if nights < 1:
        raise DomainError("Checkout must be after check-in")
    if nights > MAXIMUM_NIGHTS:
        raise DomainError(f"A stay can be at most {MAXIMUM_NIGHTS} nights")
    prices = []
    for offset in range(nights):
        night = check_in + timedelta(days=offset)
        prices.append((night, nightly_price(property_record, night)))
    accommodation = sum((price for _, price in prices), Decimal(0))
    return Quote(
        nights,
        prices,
        accommodation.quantize(CENTS),
        Decimal(property_record.cleaning_fee).quantize(CENTS),
        (accommodation + property_record.cleaning_fee).quantize(CENTS),
        property_record.currency,
    )


def suggest_prices(session: Session, property_record: Property, today: date | None = None) -> list[dict]:
    """Suggest changes for the next eight weeks from occupancy. Nothing is changed here."""
    today = today or local_today(property_record)
    horizon = today + timedelta(days=56)
    bookings = (
        session.query(Booking)
        .filter(
            Booking.property_id == property_record.id,
            Booking.status.in_(BLOCKING_STATUSES),
            Booking.check_in < horizon,
            Booking.check_out > today,
        )
        .all()
    )
    taken = {
        booking.check_in + timedelta(days=offset)
        for booking in bookings
        for offset in range((booking.check_out - booking.check_in).days)
    }
    suggestions = []
    for week in range(8):
        start = today + timedelta(days=week * 7)
        nights = [start + timedelta(days=offset) for offset in range(7)]
        free = [night for night in nights if night not in taken]
        if not free:
            continue
        occupancy = (7 - len(free)) / 7
        if week < 3 and occupancy < 0.3:
            factor, reason = Decimal("0.90"), "Few nights are booked and the dates are close"
        elif occupancy >= 0.55:
            factor, reason = Decimal("1.10"), "Most of the week is booked"
        else:
            continue
        # One suggestion per price, so a single average can never raise a night it was meant to lower.
        for current, group in groupby(nights, key=lambda night: nightly_price(property_record, night)):
            group_free = [night for night in group if night not in taken]
            if not group_free:
                continue
            suggested = (current * factor).quantize(Decimal(1), ROUND_HALF_UP)
            suggested = min(
                max(suggested, property_record.minimum_nightly_price), property_record.maximum_nightly_price
            )
            if suggested == current or (suggested > current) != (factor > 1):
                continue
            suggestions.append(
                {
                    "start_date": group_free[0].isoformat(),
                    "end_date": group_free[-1].isoformat(),
                    "current_price": str(current.quantize(CENTS)),
                    "suggested_price": str(suggested.quantize(CENTS)),
                    "occupancy_percent": round(occupancy * 100),
                    "reason": reason,
                }
            )
    return suggestions
