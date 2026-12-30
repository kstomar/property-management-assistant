"""Welcome, check-in and checkout messages. Each is written once per booking."""

import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import Booking, Message, Property
from app.services.common import local_today, utc_now
from app.services.guest_access import access_window
from app.services.messaging import add_message, conversation_for_booking

logger = logging.getLogger(__name__)
MESSAGE_TIME = time(10)  # Local time. Welcome and checkout messages are not sent at night.


def _day(value) -> str:
    return f"{value.day} {value:%B}"


def welcome_message(property_record: Property, booking: Booking) -> str:
    names = booking.guest.full_name.split()
    greeting = f"Hello {names[0]}, welcome!" if names else "Hello, and welcome!"
    return (
        f"{greeting} We look forward to hosting you at {property_record.name} from "
        f"{_day(booking.check_in)} to {_day(booking.check_out)}.\n\n"
        f"Check-in is from {property_record.check_in_time:%H:%M} and checkout is by "
        f"{property_record.check_out_time:%H:%M}. We will send your access details shortly before you arrive. "
        "Reply here if you have any questions."
    )


def check_in_message(property_record: Property, booking: Booking) -> str:
    lines = [
        f"Your stay at {property_record.name} is almost here. Check-in is from {property_record.check_in_time:%H:%M}.",
        f"Address: {property_record.address}",
    ]
    if property_record.access_code:
        lines.append("Door code: {{access_code}}")
    if property_record.access_instructions:
        lines.append("How to get in: {{access_instructions}}")
    if property_record.wifi_password:
        lines.append(f"Wi-Fi: {property_record.wifi_network}, password {{{{wifi_password}}}}")
    if property_record.house_rules:
        lines.append("House rules:\n" + "\n".join(f"- {rule}" for rule in property_record.house_rules))
    return "\n\n".join(lines)


def checkout_message(property_record: Property, booking: Booking) -> str:
    return (
        f"We hope you are enjoying your stay. Checkout is tomorrow by {property_record.check_out_time:%H:%M}. "
        "Before you leave, please close the windows, lock the door and send us a message. Safe travels!"
    )


def _due_messages(property_record: Property, booking: Booking, now: datetime) -> dict:
    zone, today = ZoneInfo(property_record.timezone), local_today(property_record, now)
    opens, closes = access_window(property_record, booking)
    if now >= closes:
        return {}
    due = {}
    is_daytime = now >= datetime.combine(today, MESSAGE_TIME, zone)
    if is_daytime and booking.check_in - timedelta(days=7) <= today < booking.check_in:
        due["welcome"] = welcome_message
    if opens <= now and today <= booking.check_in:
        due["check_in"] = check_in_message
    # On a one-night stay the day before checkout is the arrival day, so wait until check-in.
    arrival = datetime.combine(booking.check_in, property_record.check_in_time, zone)
    if is_daytime and now >= arrival and today == booking.check_out - timedelta(days=1):
        due["checkout"] = checkout_message
    return due


def _write_due_messages(session: Session, property_record: Property, booking: Booking, now: datetime) -> int:
    created = 0
    for name, build in _due_messages(property_record, booking, now).items():
        key = f"{name}:{booking.id}:{booking.check_in}:{booking.check_out}"
        if session.query(Message.id).filter_by(automation_key=key).first():
            continue
        conversation = conversation_for_booking(session, booking)
        can_send = property_record.auto_send_enabled and conversation.channel != "manual"
        add_message(
            session,
            conversation,
            direction="outbound",
            status="queued" if can_send else "draft",
            subject=f"Your stay at {property_record.name}"[:200],
            body=build(property_record, booking),
            agent_name="check_in" if name != "welcome" else "guest_communication",
            automation_key=key,
        )
        created += 1
    return created


def create_due_messages(session: Session, now: datetime | None = None) -> int:
    now = now or utc_now()
    created = 0
    rows = (
        session.query(Booking, Property)
        .join(Property, Property.id == Booking.property_id)
        .filter(
            Booking.status == "confirmed",
            Booking.guest_id.isnot(None),
            Booking.checked_out_at.is_(None),
            Booking.check_out >= now.date() - timedelta(days=1),
            Booking.check_in <= now.date() + timedelta(days=9),
        )
        .all()
    )
    for booking, property_record in rows:
        booking_id = booking.id
        try:
            with session.begin_nested():
                created += _write_due_messages(session, property_record, booking, now)
        except Exception:  # One bad booking must not stop messages for the others.
            logger.exception("Could not write scheduled messages for booking %s", booking_id)
    session.commit()
    return created
