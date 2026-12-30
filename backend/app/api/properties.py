import secrets
from contextlib import suppress
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import schemas
from app.api.records import merge_changes
from app.config import get_settings
from app.database import get_session
from app.integrations.google_calendar import move_events
from app.integrations.ical import validate_public_url
from app.models import CalendarConflict, CalendarFeed, PriceRule, Property
from app.services.approvals import add_price_rule
from app.services.calendar_sync import sync_feed
from app.services.common import DomainError, audit, get_or_404
from app.services.pricing import suggest_prices

router = APIRouter(tags=["properties"])
SECRET_FIELDS = ("access_code", "access_instructions", "wifi_password")


def present(record: Property) -> dict[str, Any]:
    """Say which secrets are set without returning them."""
    values = {name: getattr(record, name) for name in schemas.PropertyInput.model_fields}
    secrets_set = {name: bool(getattr(record, name)) for name in SECRET_FIELDS}
    export_url = f"{get_settings().public_url.rstrip('/')}/api/calendar/{record.calendar_export_token}.ics"
    return {
        "id": record.id,
        **values,
        "secrets_set": secrets_set,
        "calendar_export_url": export_url,
        "google_calendar_error": record.google_calendar_error,
    }


@router.get("/properties")
def list_properties(session: Session = Depends(get_session)):
    return [present(record) for record in session.query(Property).order_by(Property.id)]


@router.post("/properties", status_code=201)
def create_property(data: schemas.PropertyInput, session: Session = Depends(get_session)):
    record = Property(**data.model_dump(), calendar_export_token=secrets.token_urlsafe(32))
    session.add(record)
    session.flush()
    audit(session, "owner", "property.created", f"property:{record.id}")
    session.commit()
    return present(record)


@router.patch("/properties/{property_id}")
def update_property(
    property_id: int, changes: dict[str, Any] = Body(...), session: Session = Depends(get_session)
):
    record = get_or_404(session, Property, property_id)
    previous_calendar = record.google_calendar_id
    for name, value in merge_changes(schemas.PropertyInput, record, changes).items():
        setattr(record, name, value)
    if record.google_calendar_id != previous_calendar:
        record.google_calendar_error = None
        move_events(session, property_id)
    audit(session, "owner", "property.updated", f"property:{property_id}", fields=sorted(changes))
    session.commit()
    return present(record)


@router.put("/properties/{property_id}/secrets")
def update_secrets(property_id: int, data: schemas.SecretsInput, session: Session = Depends(get_session)):
    record = get_or_404(session, Property, property_id)
    changes = data.model_dump(exclude_none=True)
    for name, value in changes.items():
        setattr(record, name, value or None)
    audit(session, "owner", "property.secrets_updated", f"property:{property_id}", fields=sorted(changes))
    session.commit()
    return present(record)


@router.post("/properties/{property_id}/secrets/reveal")
def reveal_secrets(property_id: int, session: Session = Depends(get_session)):
    record = get_or_404(session, Property, property_id)
    audit(session, "owner", "property.secrets_viewed", f"property:{property_id}")
    session.commit()
    return {name: getattr(record, name) for name in SECRET_FIELDS}


class PriceRuleOutput(schemas.Output):
    name: str
    start_date: date
    end_date: date
    nightly_price: Decimal


@router.get("/price-rules", response_model=list[PriceRuleOutput])
def list_price_rules(property_id: int, session: Session = Depends(get_session)):
    return session.query(PriceRule).filter_by(property_id=property_id).order_by(PriceRule.id.desc()).all()


@router.post("/price-rules", response_model=PriceRuleOutput, status_code=201)
def create_price_rule(data: schemas.PriceRuleInput, session: Session = Depends(get_session)):
    rule = add_price_rule(
        session,
        get_or_404(session, Property, data.property_id),
        name=data.name,
        start_date=data.start_date,
        end_date=data.end_date,
        price=data.nightly_price,
        actor="owner",
    )
    session.commit()
    return rule


@router.delete("/price-rules/{rule_id}", status_code=204)
def delete_price_rule(rule_id: int, session: Session = Depends(get_session)):
    session.delete(get_or_404(session, PriceRule, rule_id))
    audit(session, "owner", "price.removed", f"price_rule:{rule_id}")
    session.commit()


@router.get("/price-suggestions")
def list_price_suggestions(property_id: int, session: Session = Depends(get_session)):
    return suggest_prices(session, get_or_404(session, Property, property_id))


class FeedOutput(schemas.Output):
    """The link itself is private and is never returned."""

    name: str
    source: str
    is_active: bool
    last_synced_at: datetime | None
    last_error: str | None


@router.get("/calendar-feeds", response_model=list[FeedOutput])
def list_feeds(property_id: int, session: Session = Depends(get_session)):
    return session.query(CalendarFeed).filter_by(property_id=property_id).order_by(CalendarFeed.id).all()


@router.post("/calendar-feeds", response_model=FeedOutput, status_code=201)
def create_feed(data: schemas.CalendarFeedInput, session: Session = Depends(get_session)):
    get_or_404(session, Property, data.property_id)
    validate_public_url(data.url)
    feed = CalendarFeed(**data.model_dump())
    session.add(feed)
    session.flush()
    audit(session, "owner", "calendar_feed.created", f"calendar_feed:{feed.id}")
    session.commit()
    with suppress(DomainError):  # The worker may already have started this import.
        sync_feed(session, feed)
    session.refresh(feed)
    return feed


@router.post("/calendar-feeds/{feed_id}/sync")
def sync_now(feed_id: int, session: Session = Depends(get_session)):
    feed = get_or_404(session, CalendarFeed, feed_id)
    return sync_feed(session, feed) | {"error": feed.last_error}


@router.delete("/calendar-feeds/{feed_id}", status_code=204)
def delete_feed(feed_id: int, session: Session = Depends(get_session)):
    """Remove a feed. Bookings already imported stay and become ordinary bookings."""
    session.delete(get_or_404(session, CalendarFeed, feed_id))
    audit(session, "owner", "calendar_feed.deleted", f"calendar_feed:{feed_id}")
    session.commit()


class ConflictOutput(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    check_in: date
    check_out: date
    detail: str


@router.get("/calendar-conflicts", response_model=list[ConflictOutput])
def list_conflicts(property_id: int, session: Session = Depends(get_session)):
    return session.query(CalendarConflict).filter_by(property_id=property_id).order_by(CalendarConflict.check_in).all()
