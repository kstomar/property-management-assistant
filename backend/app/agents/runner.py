import logging

from sqlalchemy.orm import Session

from app.agents.graph import GRAPH, Context, State
from app.agents.language_model import get_chat_model
from app.agents.tools import AgentTools
from app.models import Conversation, Message, Property, Review
from app.services.common import utc_now
from app.services.messaging import add_message

logger = logging.getLogger(__name__)


def ask_owner_assistant(session: Session, property_record: Property, message: str, history: list[str]) -> State:
    tools = AgentTools(session, property_record)
    return GRAPH.invoke(
        {"message": message, "audience": "owner", "history": history}, context=Context(tools, get_chat_model())
    )


def draft_review_response(session: Session, review: Review) -> Review:
    tools = AgentTools(session, session.get(Property, review.property_id), review=review)
    GRAPH.invoke(
        {"message": "Draft a response to this review", "audience": "owner", "agent": "review_response"},
        context=Context(tools, get_chat_model()),
    )
    return review


def answer_guest(session: Session, inbound: Message) -> Message:
    """Write a reply to a guest. It stays a draft unless the owner turned on automatic sending."""
    conversation = session.get(Conversation, inbound.conversation_id)
    property_record = session.get(Property, conversation.property_id)
    earlier = (
        session.query(Message)
        .filter(
            Message.conversation_id == conversation.id,
            Message.id < inbound.id,
            Message.status.in_(("received", "sent")),
        )
        .order_by(Message.id.desc())
        .limit(8)
        .all()
    )
    history = [
        f"{'Guest' if message.direction == 'inbound' else 'Property'}: {message.body[:1000]}"
        for message in reversed(earlier)
    ]
    state = GRAPH.invoke(
        {"message": inbound.body, "audience": "guest", "history": history},
        context=Context(AgentTools(session, property_record, conversation), get_chat_model()),
    )
    can_send = property_record.auto_send_enabled and conversation.channel != "manual" and not state["needs_owner"]
    return add_message(
        session,
        conversation,
        direction="outbound",
        status="queued" if can_send else "draft",
        body=state["reply"],
        agent_name=state["agent"],
    )


def process_inbound(session: Session, limit: int = 20) -> int:
    """Answer guest messages that have no reply yet."""
    processed = 0
    for _ in range(limit):
        message = (
            session.query(Message)
            .filter(Message.direction == "inbound", Message.processed_at.is_(None))
            .order_by(Message.id)
            .with_for_update(skip_locked=True)
            .first()
        )
        if message is None:
            session.commit()
            break
        message_id = message.id
        try:
            message.processed_at = utc_now()
            answer_guest(session, message)
            session.commit()
            processed += 1
        except Exception as error:  # One bad message must not block the others.
            session.rollback()
            logger.exception("Could not draft a reply to message %s", message_id)
            failed = session.get(Message, message_id)
            failed.processed_at, failed.error = utc_now(), f"No draft was written: {type(error).__name__}"
            session.commit()
    return processed
