from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.models import ApprovalRequest, Booking, Conversation, Guest, PriceRule, Property
from app.services.availability import check_availability
from app.services.bookings import UNAVAILABLE, create_booking
from app.services.common import DomainError, audit, utc_now
from app.services.guest_access import has_ended


def request_approval(
    session: Session,
    *,
    property_id: int,
    kind: str,
    summary: str,
    payload: dict,
    requested_by: str,
    conversation_id: int | None = None,
) -> ApprovalRequest:
    """Record a proposal. An identical pending proposal is reused instead of repeated."""
    pending = session.query(ApprovalRequest).filter_by(
        property_id=property_id, kind=kind, conversation_id=conversation_id, status="pending"
    )
    for request in pending:
        if request.payload == payload:
            return request
    request = ApprovalRequest(
        property_id=property_id,
        kind=kind,
        summary=summary,
        payload=payload,
        requested_by=requested_by,
        conversation_id=conversation_id,
    )
    session.add(request)
    session.flush()
    audit(session, requested_by, "approval.requested", f"approval:{request.id}", kind=kind)
    return request


def add_price_rule(
    session: Session, property_record: Property, *, name: str, start_date: date, end_date: date, price: Decimal, actor: str
) -> PriceRule:
    if end_date < start_date:
        raise DomainError("The end date must not be before the start date")
    if not property_record.minimum_nightly_price <= price <= property_record.maximum_nightly_price:
        raise DomainError(
            f"The price must be between {property_record.minimum_nightly_price} "
            f"and {property_record.maximum_nightly_price}"
        )
    rule = PriceRule(
        property_id=property_record.id, name=name, start_date=start_date, end_date=end_date, nightly_price=price
    )
    session.add(rule)
    session.flush()
    audit(session, actor, "price.approved", f"price_rule:{rule.id}", price=str(price))
    return rule


def _create_booking(session: Session, request: ApprovalRequest, property_record: Property) -> str:
    payload = request.payload
    check_in, check_out = date.fromisoformat(payload["check_in"]), date.fromisoformat(payload["check_out"])
    if not check_availability(session, property_record, check_in, check_out, payload["guests"]).available:
        raise DomainError(UNAVAILABLE, 409)
    conversation = session.get(Conversation, request.conversation_id) if request.conversation_id else None
    guest_id = conversation.guest_id if conversation else None
    if conversation and guest_id is None:
        address = conversation.contact_address
        guest = Guest(
            full_name=conversation.display_name,
            phone=address if conversation.channel == "whatsapp" else None,
            email=address if conversation.channel == "email" else None,
        )
        session.add(guest)
        session.flush()
        guest_id = guest.id
    booking = create_booking(
        session,
        property_record,
        check_in=check_in,
        check_out=check_out,
        guests_count=payload["guests"],
        total_amount=Decimal(payload["total"]),
        guest_id=guest_id,
        source="direct",
        actor="owner",
    )
    if conversation:
        current = conversation.booking
        if (
            current
            and current.status == "confirmed"
            and current.guest_id == conversation.guest_id
            and not has_ended(property_record, current, utc_now())
        ):
            # Moving the link now would cut off access details for the stay the guest already has.
            return f"Booking {booking.id} created. The conversation stays linked to the guest's earlier booking."
        conversation.booking_id, conversation.guest_id = booking.id, guest_id
        # WhatsApp proves the sender's number. Other channels need the owner to verify the guest.
        conversation.guest_verified = conversation.guest_verified or conversation.channel == "whatsapp"
    return f"Booking {booking.id} created"


def _change_price(session: Session, request: ApprovalRequest, property_record: Property) -> str:
    payload = request.payload
    try:
        price = Decimal(payload["price"])
    except InvalidOperation as error:
        raise DomainError("The price is not a number") from error
    rule = add_price_rule(
        session,
        property_record,
        name="Approved suggestion",
        start_date=date.fromisoformat(payload["start_date"]),
        end_date=date.fromisoformat(payload["end_date"]),
        price=price,
        actor="owner",
    )
    return f"Price rule {rule.id} created"


def _refund(session: Session, request: ApprovalRequest, property_record: Property) -> str:
    booking_id = request.payload.get("booking_id")
    if booking_id and session.get(Booking, booking_id) is None:
        raise DomainError("Booking not found", 404)
    return "Decision recorded. No money was moved: issue the refund on the booking platform or with your bank."


HANDLERS = {"create_booking": _create_booking, "price_change": _change_price, "refund": _refund}


def decide(session: Session, request_id: int, approve: bool) -> ApprovalRequest:
    """Apply the owner's decision once. The row lock stops a double click from acting twice."""
    request = session.query(ApprovalRequest).filter_by(id=request_id).with_for_update().one_or_none()
    if request is None:
        raise DomainError("ApprovalRequest not found", 404)
    if request.status != "pending":
        raise DomainError("This request was already decided", 409)
    if approve:
        request.result = HANDLERS[request.kind](session, request, session.get(Property, request.property_id))
    request.status = "approved" if approve else "rejected"
    request.decided_at = utc_now()
    audit(session, "owner", f"approval.{request.status}", f"approval:{request.id}", kind=request.kind)
    return request
