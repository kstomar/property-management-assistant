"""Decides who may receive access codes, and fills them in at the moment of sending."""

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import Booking, Conversation, Guest, Message, Property
from app.services.common import DomainError, audit, utc_now

PLACEHOLDER = re.compile(r"\{\{\s*(access_code|access_instructions|wifi_password)\s*\}\}")


def access_window(property_record: Property, booking: Booking) -> tuple[datetime, datetime]:
    zone = ZoneInfo(property_record.timezone)
    arrival = datetime.combine(booking.check_in, property_record.check_in_time, zone)
    departure = datetime.combine(booking.check_out, property_record.check_out_time, zone)
    return arrival - timedelta(hours=property_record.access_release_hours), departure


def has_ended(property_record: Property, booking: Booking, now: datetime) -> bool:
    return booking.checked_out_at is not None or now >= access_window(property_record, booking)[1]


def contact_matches(conversation: Conversation, guest: Guest | None) -> bool:
    """True when messages in this conversation reach the guest's current phone number or email address."""
    if conversation.channel == "manual":
        return True
    current = guest and (guest.phone if conversation.channel == "whatsapp" else guest.email)
    return bool(current and conversation.contact_address and current.lower() == conversation.contact_address.lower())


def recheck_conversations(session: Session, booking: Booking) -> None:
    """After a booking gets a different guest, stop trusting conversations held with someone else."""
    guest = session.get(Guest, booking.guest_id) if booking.guest_id else None
    for conversation in session.query(Conversation).filter_by(booking_id=booking.id):
        if conversation.guest_id is None and guest and contact_matches(conversation, guest):
            conversation.guest_id = guest.id  # The owner only now recorded who this guest is.
        elif conversation.guest_id != booking.guest_id:
            conversation.guest_verified = False


def access_denial_reason(session: Session, conversation: Conversation, now: datetime | None = None) -> str | None:
    """Return None when the guest may receive property secrets, otherwise the reason they may not."""
    now = now or utc_now()
    booking = conversation.booking
    if not conversation.guest_verified:
        return "the guest has not been verified"
    if booking is None or booking.property_id != conversation.property_id:
        return "no booking is linked to this conversation"
    if conversation.guest_id != booking.guest_id:
        return "the booking has a different guest"
    if booking.status != "confirmed":
        return "the booking is not confirmed"
    if booking.checked_out_at:
        return "the guest has checked out"
    opens, closes = access_window(session.get(Property, booking.property_id), booking)
    if now < opens:
        return f"access details are released from {opens:%d %B %Y at %H:%M}"
    if now >= closes:
        return "the stay has ended"
    return None


def render_for_sending(
    session: Session, message: Message, now: datetime | None = None, record_release: bool = True
) -> str:
    """Replace placeholders after checking access again. The result must not be stored or logged."""
    needed = set(PLACEHOLDER.findall(message.body))
    if not needed:
        return message.body
    conversation = session.get(Conversation, message.conversation_id)
    reason = access_denial_reason(session, conversation, now)
    if reason:
        raise DomainError(f"Access details withheld: {reason}", 403)
    property_record = session.get(Property, conversation.property_id)
    values = {name: getattr(property_record, name) for name in needed}
    missing = sorted(name for name, value in values.items() if not value)
    if missing:
        raise DomainError(f"Add {', '.join(missing).replace('_', ' ')} in property settings first")
    if record_release:
        audit(session, "system", "access.released", f"booking:{conversation.booking_id}", fields=sorted(needed))
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], message.body)
