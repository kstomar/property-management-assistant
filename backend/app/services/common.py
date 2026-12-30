from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import AuditLog, Property


MAXIMUM_NIGHTS = 365


class DomainError(Exception):
    """A rule the request broke. The API shows the message to the owner."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.message = message
        self.status = status


def utc_now() -> datetime:
    return datetime.now(UTC)


def local_today(property_record: Property, now: datetime | None = None) -> date:
    return (now or utc_now()).astimezone(ZoneInfo(property_record.timezone)).date()


def audit(session: Session, actor: str, action: str, entity: str = "", **details: Any) -> None:
    """Never pass secrets, message bodies or identity data in details."""
    session.add(AuditLog(actor=actor, action=action, entity=entity, details=details))


def get_or_404(session: Session, model: type, record_id: int):
    record = session.get(model, record_id)
    if record is None:
        raise DomainError(f"{model.__name__} not found", 404)
    return record
