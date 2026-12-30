import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal, Self
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(max_length=8000)]
Money = Annotated[Decimal, Field(ge=0, le=9_999_999, decimal_places=2)]
Lines = Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]], Field(max_length=100)]
Secret = Annotated[str, StringConstraints(max_length=2000)]


def _digits(value: str | None) -> str | None:
    digits = re.sub(r"\D", "", value or "").removeprefix("00")
    if value and not 7 <= len(digits) <= 15:
        raise ValueError("Enter the phone number with its country code")
    return digits or None


def _timezone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("Unknown time zone. Use a name such as Europe/Lisbon")
    return value


Phone = Annotated[str | None, AfterValidator(_digits)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class LoginInput(Input):
    email: str
    password: str


class Contact(BaseModel):
    name: Name
    phone: Name


class PropertyInput(Input):
    name: Name
    address: Text
    city: Annotated[str, StringConstraints(max_length=120)] = ""
    description: Text = ""
    timezone: Annotated[str, AfterValidator(_timezone)] = "UTC"
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] = "USD"
    maximum_guests: int = Field(2, ge=1, le=100)
    minimum_nights: int = Field(1, ge=1, le=365)
    check_in_time: time = time(15)
    check_out_time: time = time(11)
    base_nightly_price: Money
    minimum_nightly_price: Money
    maximum_nightly_price: Money
    cleaning_fee: Money = Decimal(0)
    amenities: Lines = []
    house_rules: Lines = []
    emergency_contacts: list[Contact] = Field([], max_length=20)
    housekeeping_instructions: Lines = []
    wifi_network: Annotated[str, StringConstraints(max_length=120)] = ""
    access_release_hours: int = Field(24, ge=0, le=168)
    auto_send_enabled: bool = False
    google_calendar_id: Annotated[
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None,
        AfterValidator(lambda value: value or None),
    ] = None

    @model_validator(mode="after")
    def check_price_limits(self) -> Self:
        if not self.minimum_nightly_price <= self.base_nightly_price <= self.maximum_nightly_price:
            raise ValueError("The standard price must be between the minimum and maximum prices")
        return self


class SecretsInput(Input):
    """Leave a field out to keep its value. Send an empty string to clear it."""

    access_code: Secret | None = None
    access_instructions: Secret | None = None
    wifi_password: Secret | None = None


class RoomInput(Input):
    property_id: int
    name: Name
    room_type: Literal["bedroom", "bathroom", "living_room", "kitchen", "outdoor", "other"] = "bedroom"
    beds: Annotated[str, StringConstraints(max_length=200)] = ""
    sleeps: int = Field(0, ge=0, le=50)
    description: Text = ""


class RecommendationInput(Input):
    property_id: int
    name: Name
    category: Name = "attraction"
    description: Text = ""
    distance: Annotated[str, StringConstraints(max_length=60)] = ""


class PriceRuleInput(Input):
    property_id: int
    name: Name
    start_date: date
    end_date: date
    nightly_price: Money


class CalendarFeedInput(Input):
    property_id: int
    name: Name
    source: Annotated[str, StringConstraints(pattern=r"^[a-z_]{2,40}$")] = "airbnb"
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class GuestInput(Input):
    full_name: Name
    email: EmailStr | None = None
    phone: Phone = None
    notes: Text = ""


class IdentityInput(Input):
    identity_document: Secret


class BookingInput(Input):
    property_id: int
    guest_id: int | None = None
    source: Name = "manual"
    status: Literal["confirmed", "blocked"] = "confirmed"
    check_in: date
    check_out: date
    guests_count: int = Field(1, ge=1, le=100)
    total_amount: Money | None = None
    notes: Text = ""


class BookingUpdate(Input):
    status: Literal["confirmed", "blocked"] | None = None
    guest_id: int | None = None
    check_in: date | None = None
    check_out: date | None = None
    guests_count: int | None = Field(None, ge=1, le=100)
    total_amount: Money | None = None
    notes: Text | None = None


class HousekeepingInput(Input):
    property_id: int
    title: Name
    scheduled_for: date
    status: Literal["scheduled", "in_progress", "done", "cancelled"] = "scheduled"
    assignee: Annotated[str, StringConstraints(max_length=120)] = ""
    checklist: Lines = []
    notes: Text = ""


class MaintenanceInput(Input):
    property_id: int
    title: Name
    description: Text = ""
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    status: Literal["open", "in_progress", "resolved"] = "open"
    vendor: Annotated[str, StringConstraints(max_length=120)] = ""
    cost: Money | None = None


class InventoryInput(Input):
    property_id: int
    name: Name
    category: Name = "supplies"
    unit: Name = "pieces"
    quantity: int = Field(0, ge=0, le=1_000_000)
    reorder_level: int = Field(0, ge=0, le=1_000_000)


class FinancialInput(Input):
    property_id: int
    kind: Literal["income", "expense"]
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    amount: Money
    occurred_on: date
    description: Text = ""


class ReviewInput(Input):
    property_id: int
    guest_name: Name
    source: Name = "airbnb"
    rating: int = Field(ge=1, le=5)
    body: Text = ""
    reviewed_on: date
    response: Text = ""
    response_status: Literal["none", "draft", "approved"] = "none"

    @model_validator(mode="after")
    def match_status_to_response(self) -> Self:
        """A saved response is a draft until it is approved, so the assistant knows it exists."""
        if self.response.strip() and self.response_status == "none":
            self.response_status = "draft"
        elif not self.response.strip() and self.response_status == "draft":
            self.response_status = "none"
        return self


class RefundInput(Input):
    booking_id: int
    amount: Money
    reason: Text


class ConversationInput(Input):
    property_id: int
    display_name: Name
    booking_id: int | None = None
    guest_verified: bool = False


class ConversationUpdate(Input):
    booking_id: int | None = None
    guest_verified: bool | None = None


class MessageInput(Input):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class AssistantInput(MessageInput):
    property_id: int
    history: list[Text] = Field([], max_length=20)


class DecisionInput(Input):
    approve: bool
