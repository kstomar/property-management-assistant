from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.integrations import email, whatsapp
from app.models import Booking, Conversation, Message, Property
from app.services.common import DomainError, audit, utc_now
from app.services.guest_access import contact_matches, render_for_sending

STUCK_AFTER = timedelta(minutes=10)


def add_message(session: Session, conversation: Conversation, **fields) -> Message:
    message = Message(conversation_id=conversation.id, **fields)
    session.add(message)
    conversation.last_message_at = utc_now()
    session.flush()
    return message


def conversation_for_booking(session: Session, booking: Booking) -> Conversation:
    """Find or open the conversation for a booking, using the contact details on the booking."""
    settings, guest = get_settings(), booking.guest
    linked = session.query(Conversation).filter_by(booking_id=booking.id, guest_id=booking.guest_id)
    for existing in linked.order_by(Conversation.id.desc()):
        if contact_matches(existing, guest):
            return existing
    if guest and guest.phone and settings.whatsapp_configured:
        channel, address = "whatsapp", guest.phone
    elif guest and guest.email and settings.email_configured:
        channel, address = "email", guest.email
    else:
        channel, address = "manual", None
    conversation = Conversation(
        property_id=booking.property_id,
        booking_id=booking.id,
        guest_id=booking.guest_id,
        channel=channel,
        contact_address=address,
        display_name=guest.full_name if guest else "Guest",
        guest_verified=True,
    )
    session.add(conversation)
    session.flush()
    return conversation


def waiting_by_conversation(session: Session, property_id: int) -> dict[int, dict[str, int]]:
    """Count what the owner still has to look at in each conversation."""
    in_property = Message.conversation_id == Conversation.id, Conversation.property_id == property_id
    waiting = {
        conversation_id: {"drafts": drafts, "failed": failed, "unanswered": 0}
        for conversation_id, drafts, failed in session.query(
            Message.conversation_id,
            func.count().filter(Message.status == "draft"),
            func.count().filter(Message.status == "failed"),
        )
        .filter(*in_property)
        .group_by(Message.conversation_id)
    }
    # A guest message with nothing after it has no reply, not even a draft.
    latest = select(func.max(Message.id)).where(*in_property).group_by(Message.conversation_id).correlate(None)
    for (conversation_id,) in session.query(Message.conversation_id).filter(
        Message.id.in_(latest), Message.direction == "inbound"
    ):
        waiting[conversation_id]["unanswered"] = 1
    return waiting


def approve_message(session: Session, message: Message, actor: str) -> str | None:
    """Queue a draft. On the manual channel, return the final text for the owner to copy."""
    if message.direction != "outbound" or message.status not in ("draft", "failed"):
        raise DomainError("Only drafts and failed messages can be sent", 409)
    conversation = session.get(Conversation, message.conversation_id)
    is_manual = conversation.channel == "manual"
    # Fail now, not at delivery, when access is not allowed.
    text = render_for_sending(session, message, record_release=is_manual)
    audit(session, actor, "message.approved", f"message:{message.id}", channel=conversation.channel)
    message.error = None
    if is_manual:
        message.status, message.sent_at = "sent", utc_now()
        return text
    message.status = "queued"
    return None


def _send(session: Session, message: Message) -> str | None:
    conversation = session.get(Conversation, message.conversation_id)
    text = render_for_sending(session, message)
    if conversation.channel == "whatsapp":
        last_inbound = (
            session.query(Message.created_at)
            .filter_by(conversation_id=conversation.id, direction="inbound")
            .order_by(Message.id.desc())
            .limit(1)
            .scalar()
        )
        in_window = bool(last_inbound and utc_now() - last_inbound < timedelta(hours=24))
        return whatsapp.send_text(conversation.contact_address, text, in_reply_window=in_window)
    if conversation.channel == "email":
        property_record = session.get(Property, conversation.property_id)
        email.send_email(conversation.contact_address, message.subject or property_record.name, text)
        return None
    raise DomainError("This conversation has no connected channel")


def deliver_queued(session: Session, limit: int = 20) -> int:
    """Send queued messages. A message is claimed first, so two workers cannot send it twice."""
    now: datetime = utc_now()
    session.query(Message).filter(Message.status == "sending", Message.processed_at < now - STUCK_AFTER).update(
        {"status": "failed", "error": "Delivery was interrupted. Check the channel before sending again."}
    )
    session.commit()
    delivered = 0
    for _ in range(limit):
        message = (
            session.query(Message)
            .filter_by(status="queued")
            .order_by(Message.id)
            .with_for_update(skip_locked=True)
            .first()
        )
        if message is None:
            session.commit()
            break
        message.status, message.processed_at = "sending", utc_now()
        session.commit()
        try:
            external_id = _send(session, message)
            message.external_id = external_id or message.external_id
            message.status, message.sent_at = "sent", utc_now()
            delivered += 1
        except Exception as error:  # Any provider failure must be recorded, not retried blindly.
            message.status = "failed"
            message.error = error.message if isinstance(error, DomainError) else type(error).__name__
        session.commit()
    return delivered
