from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, Text, Time, func, text
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.crypto import EncryptedText
from app.database import Base

Money = Numeric(12, 2)
Timestamp = DateTime(timezone=True)


class Record(Base):
    __abstract__ = True

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class Owner(Record):
    """The single account. The check constraint makes a second owner impossible."""

    __tablename__ = "owners"
    __table_args__ = (CheckConstraint("id = 1", name="single_owner"),)

    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str] = mapped_column(Text)


class Property(Record):
    __tablename__ = "properties"

    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(String(120), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    maximum_guests: Mapped[int] = mapped_column(default=2)
    minimum_nights: Mapped[int] = mapped_column(default=1)
    check_in_time: Mapped[time] = mapped_column(Time, default=time(15))
    check_out_time: Mapped[time] = mapped_column(Time, default=time(11))
    base_nightly_price: Mapped[Decimal] = mapped_column(Money)
    minimum_nightly_price: Mapped[Decimal] = mapped_column(Money)
    maximum_nightly_price: Mapped[Decimal] = mapped_column(Money)
    cleaning_fee: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    amenities: Mapped[list[str]] = mapped_column(JSONB, default=list)
    house_rules: Mapped[list[str]] = mapped_column(JSONB, default=list)
    emergency_contacts: Mapped[list[dict[str, str]]] = mapped_column(JSONB, default=list)
    housekeeping_instructions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    wifi_network: Mapped[str] = mapped_column(String(120), default="")
    wifi_password: Mapped[str | None] = mapped_column(EncryptedText)
    access_code: Mapped[str | None] = mapped_column(EncryptedText)
    access_instructions: Mapped[str | None] = mapped_column(EncryptedText)
    access_release_hours: Mapped[int] = mapped_column(default=24)
    auto_send_enabled: Mapped[bool] = mapped_column(default=False)
    google_calendar_id: Mapped[str | None] = mapped_column(String(300))
    google_calendar_error: Mapped[str | None] = mapped_column(Text)
    calendar_export_token: Mapped[str] = mapped_column(String(64), unique=True)

    rooms: Mapped[list["Room"]] = relationship(cascade="all, delete-orphan", order_by="Room.id")
    recommendations: Mapped[list["LocalRecommendation"]] = relationship(
        cascade="all, delete-orphan", order_by="LocalRecommendation.id"
    )
    price_rules: Mapped[list["PriceRule"]] = relationship(cascade="all, delete-orphan", order_by="PriceRule.id")
    calendar_feeds: Mapped[list["CalendarFeed"]] = relationship(
        cascade="all, delete-orphan", order_by="CalendarFeed.id"
    )


class PropertyRecord(Record):
    __abstract__ = True

    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), index=True)


class Room(PropertyRecord):
    __tablename__ = "rooms"

    name: Mapped[str] = mapped_column(String(120))
    room_type: Mapped[str] = mapped_column(String(40), default="bedroom")
    beds: Mapped[str] = mapped_column(String(200), default="")
    sleeps: Mapped[int] = mapped_column(default=0)
    description: Mapped[str] = mapped_column(Text, default="")


class LocalRecommendation(PropertyRecord):
    __tablename__ = "local_recommendations"

    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60), default="attraction")
    description: Mapped[str] = mapped_column(Text, default="")
    distance: Mapped[str] = mapped_column(String(60), default="")


class PriceRule(PropertyRecord):
    """An owner-approved nightly price for a date range. The newest matching rule wins."""

    __tablename__ = "price_rules"
    __table_args__ = (CheckConstraint("end_date >= start_date", name="price_rule_dates"),)

    name: Mapped[str] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)  # inclusive
    nightly_price: Mapped[Decimal] = mapped_column(Money)


class Guest(Record):
    __tablename__ = "guests"

    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    phone: Mapped[str | None] = mapped_column(String(32), index=True)  # digits only
    identity_document: Mapped[str | None] = mapped_column(EncryptedText)
    notes: Mapped[str] = mapped_column(Text, default="")


class CalendarFeed(PropertyRecord):
    __tablename__ = "calendar_feeds"

    name: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(40), default="airbnb")
    url: Mapped[str] = mapped_column(EncryptedText)
    is_active: Mapped[bool] = mapped_column(default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_error: Mapped[str | None] = mapped_column(Text)


class CalendarConflict(PropertyRecord):
    """An imported reservation that overlaps an existing one. The owner must resolve it."""

    __tablename__ = "calendar_conflicts"
    __table_args__ = (Index("one_conflict_per_event", "calendar_feed_id", "external_uid", unique=True),)

    calendar_feed_id: Mapped[int] = mapped_column(ForeignKey("calendar_feeds.id", ondelete="CASCADE"))
    external_uid: Mapped[str] = mapped_column(String(500))
    check_in: Mapped[date] = mapped_column(Date)
    check_out: Mapped[date] = mapped_column(Date)
    detail: Mapped[str] = mapped_column(Text)


BLOCKING_STATUSES = ("confirmed", "blocked")


class Booking(PropertyRecord):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("check_out > check_in", name="booking_dates"),
        CheckConstraint("status IN ('confirmed', 'blocked', 'cancelled')", name="booking_status"),
        ExcludeConstraint(
            ("property_id", "="),
            (text("daterange(check_in, check_out)"), "&&"),
            name="no_double_booking",
            using="gist",
            where=text("status IN ('confirmed', 'blocked')"),
        ),
        Index("one_booking_per_event", "calendar_feed_id", "external_uid", unique=True),
    )

    guest_id: Mapped[int | None] = mapped_column(ForeignKey("guests.id", ondelete="SET NULL"), index=True)
    calendar_feed_id: Mapped[int | None] = mapped_column(ForeignKey("calendar_feeds.id", ondelete="SET NULL"))
    external_uid: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(40), default="manual")
    status: Mapped[str] = mapped_column(String(20), default="confirmed")
    check_in: Mapped[date] = mapped_column(Date, index=True)
    check_out: Mapped[date] = mapped_column(Date)
    guests_count: Mapped[int] = mapped_column(default=1)
    total_amount: Mapped[Decimal | None] = mapped_column(Money)
    notes: Mapped[str] = mapped_column(Text, default="")
    checked_in_at: Mapped[datetime | None] = mapped_column(Timestamp)
    checked_out_at: Mapped[datetime | None] = mapped_column(Timestamp)
    google_sync_pending: Mapped[bool] = mapped_column(default=True)
    # The Google Calendar that holds this booking's event now. It differs from the property's after a change.
    google_event_calendar_id: Mapped[str | None] = mapped_column(String(300))

    guest: Mapped[Guest | None] = relationship()


class Conversation(PropertyRecord):
    __tablename__ = "conversations"

    guest_id: Mapped[int | None] = mapped_column(ForeignKey("guests.id", ondelete="SET NULL"))
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"), index=True)
    channel: Mapped[str] = mapped_column(String(20), default="manual")  # whatsapp, email, manual
    contact_address: Mapped[str | None] = mapped_column(String(320), index=True)
    display_name: Mapped[str] = mapped_column(String(200), default="Guest")
    guest_verified: Mapped[bool] = mapped_column(default=False)
    last_message_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())

    booking: Mapped[Booking | None] = relationship()
    messages: Mapped[list["Message"]] = relationship(cascade="all, delete-orphan", order_by="Message.id")


class Message(Record):
    """Bodies hold placeholders such as {{access_code}}, never the secret itself."""

    __tablename__ = "messages"

    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    direction: Mapped[str] = mapped_column(String(10))  # inbound, outbound
    status: Mapped[str] = mapped_column(String(20), index=True)
    body: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(String(200), default="")
    agent_name: Mapped[str | None] = mapped_column(String(60))
    external_id: Mapped[str | None] = mapped_column(String(300), unique=True)
    automation_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    processed_at: Mapped[datetime | None] = mapped_column(Timestamp)
    sent_at: Mapped[datetime | None] = mapped_column(Timestamp)
    error: Mapped[str | None] = mapped_column(Text)


class HousekeepingTask(PropertyRecord):
    __tablename__ = "housekeeping_tasks"

    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    scheduled_for: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    assignee: Mapped[str] = mapped_column(String(120), default="")
    checklist: Mapped[list[str]] = mapped_column(JSONB, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")


class MaintenanceRequest(PropertyRecord):
    __tablename__ = "maintenance_requests"

    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(20), default="normal")
    status: Mapped[str] = mapped_column(String(20), default="open")
    reported_by: Mapped[str] = mapped_column(String(120), default="owner")
    vendor: Mapped[str] = mapped_column(String(120), default="")
    cost: Mapped[Decimal | None] = mapped_column(Money)


class InventoryItem(PropertyRecord):
    __tablename__ = "inventory_items"
    __table_args__ = (CheckConstraint("quantity >= 0", name="inventory_not_negative"),)

    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60), default="supplies")
    unit: Mapped[str] = mapped_column(String(30), default="pieces")
    quantity: Mapped[int] = mapped_column(default=0)
    reorder_level: Mapped[int] = mapped_column(default=0)


class FinancialEntry(PropertyRecord):
    __tablename__ = "financial_entries"
    __table_args__ = (
        CheckConstraint("kind IN ('income', 'expense')", name="financial_entry_kind"),
        CheckConstraint("amount >= 0", name="financial_entry_amount"),
    )

    # Set only on the entry created automatically for a booking, so there is at most one.
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), unique=True)
    kind: Mapped[str] = mapped_column(String(10))
    category: Mapped[str] = mapped_column(String(60))
    amount: Mapped[Decimal] = mapped_column(Money)
    occurred_on: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(Text, default="")


class Review(PropertyRecord):
    __tablename__ = "reviews"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="review_rating"),)

    guest_name: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(40), default="airbnb")
    rating: Mapped[int]
    body: Mapped[str] = mapped_column(Text, default="")
    reviewed_on: Mapped[date] = mapped_column(Date)
    response: Mapped[str] = mapped_column(Text, default="")
    response_status: Mapped[str] = mapped_column(String(20), default="none")  # none, draft, approved


class ApprovalRequest(PropertyRecord):
    __tablename__ = "approval_requests"

    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(30))  # create_booking, price_change, refund
    summary: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    requested_by: Mapped[str] = mapped_column(String(60))
    decided_at: Mapped[datetime | None] = mapped_column(Timestamp)
    result: Mapped[str] = mapped_column(Text, default="")


class AuditLog(Record):
    __tablename__ = "audit_logs"

    actor: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity: Mapped[str] = mapped_column(String(80), default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
