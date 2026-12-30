from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import schemas
from app.agents.runner import answer_guest
from app.database import get_session
from app.models import Booking, Conversation, Message, Property
from app.redis_client import wake_worker
from app.services.common import DomainError, audit, get_or_404, utc_now
from app.services.guest_access import access_denial_reason
from app.services.messaging import add_message, approve_message, waiting_by_conversation

router = APIRouter(tags=["conversations"])


class MessageOutput(schemas.Output):
    direction: str
    status: str
    body: str
    agent_name: str | None
    sent_at: datetime | None
    error: str | None


class ConversationOutput(schemas.Output):
    property_id: int
    booking_id: int | None
    channel: str
    display_name: str
    guest_verified: bool
    last_message_at: datetime


@router.get("/conversations")
def list_conversations(property_id: int, session: Session = Depends(get_session)):
    waiting = waiting_by_conversation(session, property_id)
    nothing = {"drafts": 0, "failed": 0, "unanswered": 0}
    rows = (
        session.query(Conversation)
        .filter_by(property_id=property_id)
        .order_by(Conversation.last_message_at.desc())
        .limit(300)
    )
    return [ConversationOutput.model_validate(row).model_dump() | waiting.get(row.id, nothing) for row in rows]


@router.get("/conversations/{conversation_id}")
def read_conversation(conversation_id: int, session: Session = Depends(get_session)):
    conversation = get_or_404(session, Conversation, conversation_id)
    return ConversationOutput.model_validate(conversation).model_dump() | {
        "messages": [MessageOutput.model_validate(message).model_dump() for message in conversation.messages],
        "access_denial_reason": access_denial_reason(session, conversation),
    }


def _check_booking(session: Session, booking_id: int | None, property_id: int) -> Booking | None:
    if booking_id is None:
        return None
    booking = get_or_404(session, Booking, booking_id)
    if booking.property_id != property_id:
        raise DomainError("The booking belongs to another property")
    return booking


@router.post("/conversations", response_model=ConversationOutput, status_code=201)
def create_conversation(data: schemas.ConversationInput, session: Session = Depends(get_session)):
    """Open a conversation for a platform with no connected channel, such as Airbnb."""
    get_or_404(session, Property, data.property_id)
    booking = _check_booking(session, data.booking_id, data.property_id)
    conversation = Conversation(**data.model_dump(), channel="manual", guest_id=booking.guest_id if booking else None)
    session.add(conversation)
    session.commit()
    return conversation


@router.patch("/conversations/{conversation_id}", response_model=ConversationOutput)
def update_conversation(
    conversation_id: int, data: schemas.ConversationUpdate, session: Session = Depends(get_session)
):
    conversation = get_or_404(session, Conversation, conversation_id)
    changes = data.model_dump(exclude_unset=True)
    if "booking_id" in changes:
        booking = _check_booking(session, changes["booking_id"], conversation.property_id)
        if conversation.booking_id != changes["booking_id"]:
            # A new booking means new access rights, so the owner must verify the guest again.
            conversation.guest_verified = False
        conversation.booking_id = changes["booking_id"]
        conversation.guest_id = booking.guest_id if booking else None
    if changes.get("guest_verified") is not None:
        conversation.guest_verified = changes["guest_verified"]
        if conversation.guest_verified and conversation.booking_id:
            conversation.guest_id = session.get(Booking, conversation.booking_id).guest_id
    audit(session, "owner", "conversation.updated", f"conversation:{conversation_id}", **changes)
    session.commit()
    return conversation


@router.post("/conversations/{conversation_id}/inbound", response_model=MessageOutput, status_code=201)
def log_guest_message(conversation_id: int, data: schemas.MessageInput, session: Session = Depends(get_session)):
    """Record a message the guest sent elsewhere, and return the assistant's draft reply."""
    conversation = get_or_404(session, Conversation, conversation_id)
    inbound = add_message(
        session, conversation, direction="inbound", status="received", body=data.body, processed_at=utc_now()
    )
    reply = answer_guest(session, inbound)
    session.commit()
    wake_worker()
    return reply


def _send(session: Session, message: Message) -> dict:
    text = approve_message(session, message, "owner")
    session.commit()
    wake_worker()
    return {"message": MessageOutput.model_validate(message).model_dump(), "text_to_copy": text}


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def write_message(conversation_id: int, data: schemas.MessageInput, session: Session = Depends(get_session)):
    conversation = get_or_404(session, Conversation, conversation_id)
    message = add_message(session, conversation, direction="outbound", status="draft", body=data.body)
    return _send(session, message)


def _draft(session: Session, message_id: int) -> Message:
    message = session.query(Message).filter_by(id=message_id).with_for_update().one_or_none()
    if message is None:
        raise DomainError("Message not found", 404)
    if message.direction != "outbound" or message.status not in ("draft", "failed"):
        raise DomainError("Only drafts and failed messages can be changed", 409)
    return message


@router.patch("/messages/{message_id}", response_model=MessageOutput)
def edit_draft(message_id: int, data: schemas.MessageInput, session: Session = Depends(get_session)):
    message = _draft(session, message_id)
    message.body = data.body
    session.commit()
    return message


@router.post("/messages/{message_id}/send")
def send_draft(message_id: int, session: Session = Depends(get_session)):
    return _send(session, _draft(session, message_id))


@router.post("/messages/{message_id}/discard", response_model=MessageOutput)
def discard_draft(message_id: int, session: Session = Depends(get_session)):
    message = _draft(session, message_id)
    message.status = "discarded"
    session.commit()
    return message
