"""The typed tools agents may call.

Tools read data, open low-risk operational records, or request owner approval. No tool here confirms a
booking, changes a price, issues a refund or reads a secret value.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models import (
    ApprovalRequest,
    Conversation,
    HousekeepingTask,
    InventoryItem,
    MaintenanceRequest,
    Property,
    Review,
)
from app.services import approvals, availability, guest_access, pricing, reports
from app.services.common import audit, local_today


@dataclass
class AgentTools:
    session: Session
    property_record: Property
    conversation: Conversation | None = None
    review: Review | None = None

    @property
    def today(self) -> date:
        return local_today(self.property_record)

    @property
    def is_verified_guest(self) -> bool:
        conversation = self.conversation
        return bool(
            conversation
            and conversation.guest_verified
            and conversation.booking
            and conversation.booking.status == "confirmed"
            and conversation.booking.guest_id == conversation.guest_id
        )

    def property_information(self, include_address: bool) -> dict:
        record = self.property_record
        information = {
            "name": record.name,
            "city": record.city,
            "description": record.description,
            "rooms": [{"name": room.name, "beds": room.beds, "sleeps": room.sleeps} for room in record.rooms],
            "amenities": record.amenities,
            "house_rules": record.house_rules,
            "maximum_guests": record.maximum_guests,
            "minimum_nights": record.minimum_nights,
            "check_in_from": f"{record.check_in_time:%H:%M}",
            "check_out_by": f"{record.check_out_time:%H:%M}",
            "standard_nightly_price": f"{record.currency} {record.base_nightly_price}",
            "cleaning_fee": f"{record.currency} {record.cleaning_fee}",
            "local_recommendations": [
                {"name": item.name, "category": item.category, "description": item.description, "distance": item.distance}
                for item in record.recommendations
            ],
        }
        if include_address:
            information["address"] = record.address
        return information

    def check_availability(self, check_in: date, check_out: date, guests: int) -> availability.Availability:
        return availability.check_availability(self.session, self.property_record, check_in, check_out, guests)

    def quote(self, check_in: date, check_out: date) -> pricing.Quote:
        return pricing.quote(self.property_record, check_in, check_out)

    def access_denial_reason(self) -> str | None:
        if self.conversation is None:
            return "access details are only shared inside a guest conversation"
        return guest_access.access_denial_reason(self.session, self.conversation)

    def request_booking(self, check_in: date, check_out: date, guests: int, quote: pricing.Quote) -> ApprovalRequest:
        name = self.conversation.display_name if self.conversation else "the owner"
        return self._request(
            "create_booking",
            f"Booking for {name}: {check_in} to {check_out}, {guests} guests, {quote.currency} {quote.total}",
            {
                "check_in": check_in.isoformat(),
                "check_out": check_out.isoformat(),
                "guests": guests,
                "total": str(quote.total),
            },
            "booking_assistant",
        )

    def request_refund_review(self) -> ApprovalRequest:
        booking_id = self.conversation.booking_id
        return self._request(
            "refund",
            f"{self.conversation.display_name} asked about a refund for booking {booking_id}",
            {"booking_id": booking_id},
            "guest_communication",
        )

    def price_suggestions(self) -> list[dict]:
        return pricing.suggest_prices(self.session, self.property_record, self.today)

    def request_price_changes(self, suggestions: list[dict]) -> None:
        for item in suggestions:
            self._request(
                "price_change",
                f"Change {item['start_date']} to {item['end_date']} from {self.property_record.currency} "
                f"{item['current_price']} to {item['suggested_price']}: {item['reason'].lower()}",
                {key: item[key] for key in ("start_date", "end_date")} | {"price": item["suggested_price"]},
                "revenue_analysis",
            )

    def _request(self, kind: str, summary: str, payload: dict, agent: str) -> ApprovalRequest:
        return approvals.request_approval(
            self.session,
            property_id=self.property_record.id,
            conversation_id=self.conversation.id if self.conversation else None,
            kind=kind,
            summary=summary,
            payload=payload,
            requested_by=agent,
        )

    def schedule_housekeeping(self, title: str, scheduled_for: date, details: str = "") -> HousekeepingTask:
        """Add a task once. The title is cut to fit the form, and details keep the full request."""
        booking_id = self.conversation.booking_id if self.conversation else None
        notes = "\n".join(filter(None, [f"For booking {booking_id}" if booking_id else "", details[:7000]]))
        fields = {
            "property_id": self.property_record.id,
            "title": title[:120],
            "scheduled_for": scheduled_for,
            "notes": notes,
        }
        task = self.session.query(HousekeepingTask).filter_by(**fields, status="scheduled").first()
        if task is None:
            task = HousekeepingTask(**fields, checklist=[])
            self.session.add(task)
            self.session.flush()
            audit(self.session, "housekeeping", "housekeeping.scheduled", f"housekeeping_task:{task.id}")
        return task

    def upcoming_housekeeping(self) -> list[HousekeepingTask]:
        return (
            self.session.query(HousekeepingTask)
            .filter(
                HousekeepingTask.property_id == self.property_record.id,
                HousekeepingTask.status.in_(("scheduled", "in_progress")),
                HousekeepingTask.scheduled_for <= self.today + timedelta(days=14),
            )
            .order_by(HousekeepingTask.scheduled_for)
            .all()
        )

    def report_fault(self, description: str, priority: str) -> MaintenanceRequest:
        conversation_id = self.conversation.id if self.conversation else None
        is_known = self.conversation is None or self.is_verified_guest
        title = f"{'' if is_known else 'Unverified sender: '}{' '.join(description.split())}"[:120]
        fields = {"property_id": self.property_record.id, "conversation_id": conversation_id, "title": title}
        request = self.session.query(MaintenanceRequest).filter_by(**fields, status="open").first()
        if request is None:
            request = MaintenanceRequest(
                **fields,
                description=description[:4000],
                priority=priority,
                reported_by=self.conversation.display_name[:120] if self.conversation else "owner",
            )
            self.session.add(request)
            self.session.flush()
            audit(self.session, "maintenance", "maintenance.opened", f"maintenance_request:{request.id}", priority=priority)
        return request

    def open_maintenance(self) -> list[MaintenanceRequest]:
        return (
            self.session.query(MaintenanceRequest)
            .filter(
                MaintenanceRequest.property_id == self.property_record.id, MaintenanceRequest.status != "resolved"
            )
            .order_by(MaintenanceRequest.id)
            .all()
        )

    def inventory(self) -> list[InventoryItem]:
        return (
            self.session.query(InventoryItem)
            .filter_by(property_id=self.property_record.id)
            .order_by(InventoryItem.name)
            .all()
        )

    def performance(self, start: date, end: date) -> tuple[dict, dict]:
        identifier = self.property_record.id
        return (
            reports.occupancy_report(self.session, identifier, start, end),
            reports.financial_report(self.session, identifier, start, end),
        )

    def unanswered_review(self) -> Review | None:
        return self.review or (
            self.session.query(Review)
            .filter_by(property_id=self.property_record.id, response_status="none", response="")
            .order_by(Review.reviewed_on.desc(), Review.id.desc())
            .first()
        )
