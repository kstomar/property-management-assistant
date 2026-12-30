from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.integrations.whatsapp import IncomingMessage
from app.models import Booking, Conversation, Guest, Message, Property
from app.services.common import utc_now
from app.services.guest_access import has_ended
from app.services.messaging import add_message


def _booking_for_phone(session: Session, phone: str) -> Booking | None:
    """Find the current or next stay for a phone number, or the stay that has just ended."""
    now = utc_now()
    yesterday = now.date() - timedelta(days=1)
    stays = (
        session.query(Booking)
        .join(Guest)
        .filter(Guest.phone == phone, Booking.status == "confirmed", Booking.check_out >= yesterday)
        .order_by(Booking.check_in)
        .all()
    )
    open_stays = [stay for stay in stays if not has_ended(session.get(Property, stay.property_id), stay, now)]
    return open_stays[0] if open_stays else (stays[-1] if stays else None)


def receive_whatsapp(session: Session, incoming: IncomingMessage) -> bool:
    """Store one message. Return False for a repeat delivery or when no property exists."""
    if session.query(Message.id).filter_by(external_id=incoming.external_id).first():
        return False
    conversation = (
        session.query(Conversation)
        .filter_by(channel="whatsapp", contact_address=incoming.sender)
        .order_by(Conversation.last_message_at.desc())
        .first()
    )
    booking = _booking_for_phone(session, incoming.sender)
    if booking and (conversation is None or conversation.booking_id != booking.id):
        # Another phone number may already write about this booking, so the sender must match too.
        conversation = (
            session.query(Conversation)
            .filter_by(
                channel="whatsapp", contact_address=incoming.sender, booking_id=booking.id, guest_id=booking.guest_id
            )
            .first()
        )
    if conversation is None:
        property_id = booking.property_id if booking else session.query(Property.id).order_by(Property.id).limit(1).scalar()
        if property_id is None:
            return False
        conversation = Conversation(
            property_id=property_id,
            booking_id=booking.id if booking else None,
            guest_id=booking.guest_id if booking else None,
            channel="whatsapp",
            contact_address=incoming.sender,
            display_name=incoming.name,
            # Meta signs the webhook, so a number that matches the booking identifies the guest.
            guest_verified=booking is not None,
        )
        session.add(conversation)
        session.flush()
    try:
        add_message(
            session,
            conversation,
            direction="inbound",
            status="received",
            body=incoming.text[:8000],
            external_id=incoming.external_id,
        )
        session.commit()
    except IntegrityError:  # The same message arrived twice at once.
        session.rollback()
        return False
    return True
