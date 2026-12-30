"""Create, read, update and delete endpoints for records without special rules."""

from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from fastapi import APIRouter, Body, Depends
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError, create_model
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_session
from app.services.common import DomainError, audit, get_or_404


def merge_changes(schema: type[schemas.Input], record: Any, changes: dict[str, Any]) -> dict[str, Any]:
    """Validate the whole record after a change, so rules across fields still hold."""
    if "property_id" in changes:
        raise DomainError("A record cannot move to another property")
    current = {name: getattr(record, name) for name in schema.model_fields}
    try:
        return schema.model_validate(current | changes).model_dump()
    except ValidationError as error:
        raise RequestValidationError(error.errors()) from error


def _without_limits(annotation: Any) -> Any:
    """Input limits must not apply when reading: one stored value over a limit would break the whole list."""
    if get_origin(annotation) is Annotated:
        return _without_limits(get_args(annotation)[0])
    if get_origin(annotation) is list:
        return list[_without_limits(get_args(annotation)[0])]
    if get_origin(annotation) in (Union, UnionType):
        return Union[tuple(_without_limits(item) for item in get_args(annotation))]
    return str if get_origin(annotation) is Literal else annotation


def record_router(path: str, model: type, schema: type[schemas.Input], order_by: Any, extra: dict | None = None):
    router = APIRouter(prefix=f"/{path}", tags=[path])
    fields = {name: (_without_limits(field.annotation), ...) for name, field in schema.model_fields.items()}
    output = create_model(f"{model.__name__}Output", __base__=schemas.Output, **fields, **(extra or {}))

    @router.get("", response_model=list[output])
    def list_records(property_id: int, limit: int = 500, session: Session = Depends(get_session)):
        query = session.query(model).filter_by(property_id=property_id)
        return query.order_by(order_by, model.id.desc()).limit(min(max(limit, 1), 1000)).all()

    @router.post("", response_model=output, status_code=201)
    def create_record(data: schema, session: Session = Depends(get_session)):  # type: ignore[valid-type]
        get_or_404(session, models.Property, data.property_id)
        record = model(**data.model_dump())
        session.add(record)
        session.flush()
        audit(session, "owner", f"{model.__tablename__}.created", f"{model.__tablename__}:{record.id}")
        session.commit()
        return record

    @router.patch("/{record_id}", response_model=output)
    def update_record(
        record_id: int, changes: dict[str, Any] = Body(...), session: Session = Depends(get_session)
    ):
        record = get_or_404(session, model, record_id)
        _protect_booking_income(record)
        for name, value in merge_changes(schema, record, changes).items():
            setattr(record, name, value)
        audit(
            session, "owner", f"{model.__tablename__}.updated", f"{model.__tablename__}:{record_id}", fields=sorted(changes)
        )
        session.commit()
        return record

    @router.delete("/{record_id}", status_code=204)
    def delete_record(record_id: int, session: Session = Depends(get_session)):
        record = get_or_404(session, model, record_id)
        _protect_booking_income(record)
        session.delete(record)
        audit(session, "owner", f"{model.__tablename__}.deleted", f"{model.__tablename__}:{record_id}")
        session.commit()

    return router


def _protect_booking_income(record: Any) -> None:
    if isinstance(record, models.FinancialEntry) and record.booking_id:
        raise DomainError("This entry follows its booking. Change the booking amount instead.", 409)


routers = [
    record_router("rooms", models.Room, schemas.RoomInput, models.Room.id),
    record_router(
        "recommendations", models.LocalRecommendation, schemas.RecommendationInput, models.LocalRecommendation.name
    ),
    record_router(
        "housekeeping",
        models.HousekeepingTask,
        schemas.HousekeepingInput,
        models.HousekeepingTask.scheduled_for.desc(),
        {"booking_id": (int | None, None)},
    ),
    record_router(
        "maintenance",
        models.MaintenanceRequest,
        schemas.MaintenanceInput,
        models.MaintenanceRequest.created_at.desc(),
        {"reported_by": (str, "owner")},
    ),
    record_router("inventory", models.InventoryItem, schemas.InventoryInput, models.InventoryItem.name),
    record_router(
        "finances",
        models.FinancialEntry,
        schemas.FinancialInput,
        models.FinancialEntry.occurred_on.desc(),
        {"booking_id": (int | None, None)},
    ),
    record_router("reviews", models.Review, schemas.ReviewInput, models.Review.reviewed_on.desc()),
]
