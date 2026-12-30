from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import BLOCKING_STATUSES, Booking, FinancialEntry
from app.services.common import DomainError

CENTS = Decimal("0.01")


def _overlap(booking: Booking, start: date, end: date) -> int:
    return max(0, (min(booking.check_out, end) - max(booking.check_in, start)).days)


def _months(start: date, end: date) -> list[tuple[date, date]]:
    """Split [start, end) into calendar months."""
    months, cursor = [], start
    while cursor < end:
        following = date(cursor.year, cursor.month, monthrange(cursor.year, cursor.month)[1]) + timedelta(days=1)
        months.append((cursor, min(following, end)))
        cursor = following
    return months


def _occupancy(bookings: list[Booking], start: date, end: date) -> dict:
    days = (end - start).days
    booked = sum(_overlap(booking, start, end) for booking in bookings if booking.status == "confirmed")
    blocked = sum(_overlap(booking, start, end) for booking in bookings if booking.status == "blocked")
    sellable = days - blocked
    priced_nights, revenue = 0, Decimal(0)
    for booking in bookings:
        nights = _overlap(booking, start, end)
        if booking.status == "confirmed" and booking.total_amount is not None and nights:
            priced_nights += nights
            revenue += booking.total_amount * nights / (booking.check_out - booking.check_in).days
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "booked_nights": booked,
        "blocked_nights": blocked,
        "available_nights": sellable,
        "occupancy_percent": round(booked * 100 / sellable, 1) if sellable else 0,
        "average_nightly_revenue": str((revenue / priced_nights).quantize(CENTS)) if priced_nights else None,
        "revenue_per_available_night": str((revenue / sellable).quantize(CENTS)) if sellable else None,
        "nights_without_amount": booked - priced_nights,
    }


def occupancy_report(session: Session, property_id: int, start: date, end: date) -> dict:
    """Occupancy for the nights in [start, end), in total and by month."""
    if not 0 < (end - start).days <= 1100:
        raise DomainError("Choose a period between one day and three years")
    bookings = (
        session.query(Booking)
        .filter(
            Booking.property_id == property_id,
            Booking.status.in_(BLOCKING_STATUSES),
            Booking.check_in < end,
            Booking.check_out > start,
        )
        .all()
    )
    return _occupancy(bookings, start, end) | {"months": [_occupancy(bookings, *month) for month in _months(start, end)]}


def financial_report(session: Session, property_id: int, start: date, end: date) -> dict:
    """Income and expenses dated in [start, end)."""
    if not 0 < (end - start).days <= 1100:
        raise DomainError("Choose a period between one day and three years")
    entries = (
        session.query(FinancialEntry)
        .filter(
            FinancialEntry.property_id == property_id,
            FinancialEntry.occurred_on >= start,
            FinancialEntry.occurred_on < end,
        )
        .all()
    )
    totals = {"income": Decimal(0), "expense": Decimal(0)}
    categories: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    months = {month.strftime("%Y-%m"): {"income": Decimal(0), "expense": Decimal(0)} for month, _ in _months(start, end)}
    for entry in entries:
        totals[entry.kind] += entry.amount
        categories[entry.kind, entry.category] += entry.amount
        months[entry.occurred_on.strftime("%Y-%m")][entry.kind] += entry.amount
    return {
        "income": str(totals["income"].quantize(CENTS)),
        "expenses": str(totals["expense"].quantize(CENTS)),
        "profit": str((totals["income"] - totals["expense"]).quantize(CENTS)),
        "categories": [
            {"kind": kind, "category": category, "amount": str(amount)}
            for (kind, category), amount in sorted(categories.items(), key=lambda item: -item[1])
        ],
        "months": [
            {"month": month, "income": str(values["income"]), "expenses": str(values["expense"])}
            for month, values in months.items()
        ],
    }
