"""Tests run against a real PostgreSQL database and Redis, set by TEST_DATABASE_URL and REDIS_URL."""

from datetime import timedelta
from decimal import Decimal
from os import environ

import pytest

environ["DATABASE_URL"] = environ["TEST_DATABASE_URL"]
environ["WHATSAPP_APP_SECRET"] = "test-app-secret"
environ["WHATSAPP_VERIFY_TOKEN"] = "test-verify-token"
environ["ANTHROPIC_API_KEY"] = environ["OPENAI_API_KEY"] = ""

from argon2 import PasswordHasher  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app import security  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import Base, SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Booking, CalendarFeed, Conversation, Guest, Property  # noqa: E402
from app.redis_client import get_redis  # noqa: E402
from app.services.common import local_today  # noqa: E402

security.hasher = PasswordHasher(time_cost=1, memory_cost=64, parallelism=1)  # Fast hashing for tests only.


@pytest.fixture(scope="session", autouse=True)
def database():
    url = make_url(environ["TEST_DATABASE_URL"])
    assert "test" in url.database, "Refusing to run tests on a database whose name lacks 'test'"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean_state(database):
    yield
    names = ", ".join(table.name for table in Base.metadata.sorted_tables if table.name != "owners")
    with SessionLocal() as session:
        session.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        session.commit()
    get_redis().delete("rate:login")


@pytest.fixture
def session():
    with SessionLocal() as active:
        yield active


@pytest.fixture
def home(session) -> Property:
    record = Property(
        name="Test Home", address="1 Secret Street", city="Lisbon", currency="EUR", maximum_guests=6, minimum_nights=2,
        base_nightly_price=Decimal(100), minimum_nightly_price=Decimal(80), maximum_nightly_price=Decimal(200),
        cleaning_fee=Decimal(50), amenities=["Fast Wi-Fi"], house_rules=["No smoking"],
        housekeeping_instructions=["Change linen"], wifi_network="Net", wifi_password="wifi-secret-value",
        access_code="9471", access_instructions="Green door", calendar_export_token="export-token",
        emergency_contacts=[{"name": "Caretaker", "phone": "123456"}],
    )  # fmt: skip
    session.add(record)
    session.commit()
    return record


@pytest.fixture
def today(home):
    return local_today(home)


@pytest.fixture
def stay(session, home, today) -> Booking:
    """A stay in progress."""
    guest = Guest(full_name="Maya Example", phone="15550100001", email="maya@example.com")
    session.add(guest)
    session.flush()
    booking = Booking(
        property_id=home.id, guest_id=guest.id, check_in=today - timedelta(days=1), check_out=today + timedelta(days=3)
    )
    session.add(booking)
    session.commit()
    return booking


@pytest.fixture
def verified(session, stay) -> Conversation:
    conversation = Conversation(
        property_id=stay.property_id, booking_id=stay.id, guest_id=stay.guest_id, guest_verified=True,
        display_name="Maya Example",
    )  # fmt: skip
    session.add(conversation)
    session.commit()
    return conversation


@pytest.fixture
def stranger(session, home) -> Conversation:
    conversation = Conversation(property_id=home.id, display_name="Unknown")
    session.add(conversation)
    session.commit()
    return conversation


@pytest.fixture
def feed(session, home) -> CalendarFeed:
    record = CalendarFeed(property_id=home.id, name="Airbnb", source="airbnb", url="https://example.com/private.ics")
    session.add(record)
    session.commit()
    return record


@pytest.fixture
def anonymous():
    with TestClient(app, headers={"X-Requested-With": "dashboard"}) as client:
        yield client


@pytest.fixture
def client(anonymous):
    settings = get_settings()
    response = anonymous.post("/api/auth/login", json={"email": settings.owner_email, "password": settings.owner_password})
    assert response.status_code == 200
    return anonymous
