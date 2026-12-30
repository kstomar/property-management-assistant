"""Demo data: a three-bedroom Airbnb apartment in Lisbon. Every person and detail here is invented."""

import secrets
from datetime import time, timedelta
from decimal import Decimal

from app.config import get_settings
from app.database import SessionLocal
from app.models import (
    Conversation,
    FinancialEntry,
    Guest,
    HousekeepingTask,
    InventoryItem,
    LocalRecommendation,
    MaintenanceRequest,
    PriceRule,
    Property,
    Review,
    Room,
)
from app.services.bookings import create_booking
from app.services.common import local_today, utc_now
from app.services.messaging import add_message


def seed(session) -> bool:
    if session.query(Property.id).first():
        return False
    home = Property(
        name="Alfama Terrace Apartment",
        address="12 Rua do Exemplo, 1100-000 Lisbon, Portugal",
        city="Lisbon",
        description="A bright three-bedroom apartment with a private terrace in the old town.",
        timezone="Europe/Lisbon",
        currency="EUR",
        maximum_guests=6,
        minimum_nights=2,
        check_in_time=time(15),
        check_out_time=time(11),
        base_nightly_price=Decimal(180),
        minimum_nightly_price=Decimal(120),
        maximum_nightly_price=Decimal(320),
        cleaning_fee=Decimal(60),
        amenities=[
            "Fast Wi-Fi", "Full kitchen", "Washing machine", "Air conditioning", "Heating", "Private terrace",
            "Smart TV", "Cot on request", "Street parking nearby (paid)",
        ],
        house_rules=[
            "No smoking indoors", "No parties or events", "Quiet hours from 22:00 to 08:00", "Pets are not allowed",
        ],
        emergency_contacts=[
            {"name": "Emergency services", "phone": "112"},
            {"name": "Property caretaker (demo)", "phone": "+351 000 000 000"},
        ],
        housekeeping_instructions=[
            "Change all bed linen and towels", "Clean both bathrooms", "Clean the kitchen and empty the fridge",
            "Restock toilet paper, soap and coffee", "Check for damage and lost property", "Lock the terrace door",
        ],
        wifi_network="AlfamaTerrace",
        wifi_password="demo-wifi-password",
        access_code="0000",
        access_instructions="Enter the code on the keypad beside the green door, then go up to the second floor.",
        calendar_export_token=secrets.token_urlsafe(32),
    )
    home.rooms = [
        Room(name="Main bedroom", beds="1 king bed", sleeps=2, description="Terrace access and en-suite bathroom"),
        Room(name="Garden bedroom", beds="1 queen bed", sleeps=2, description="Quiet, facing the courtyard"),
        Room(name="Twin bedroom", beds="2 single beds", sleeps=2, description="Good for children"),
        Room(name="En-suite bathroom", room_type="bathroom", description="Walk-in shower"),
        Room(name="Family bathroom", room_type="bathroom", description="Bath with shower"),
        Room(name="Living room", room_type="living_room", description="Sofa, dining table for six and smart TV"),
        Room(name="Kitchen", room_type="kitchen", description="Oven, dishwasher and coffee machine"),
    ]
    home.recommendations = [
        LocalRecommendation(name="Castelo de São Jorge", category="attraction", distance="10 minutes on foot", description="Hilltop castle with views over the city"),
        LocalRecommendation(name="Miradouro de Santa Luzia", category="viewpoint", distance="5 minutes on foot", description="Tiled terrace overlooking the river"),
        LocalRecommendation(name="National Tile Museum", category="museum", distance="15 minutes by bus", description="Portuguese tiles from five centuries"),
        LocalRecommendation(name="Feira da Ladra", category="market", distance="10 minutes on foot", description="Flea market on Tuesdays and Saturdays"),
    ]  # fmt: skip
    session.add(home)
    session.flush()
    today = local_today(home)
    session.add(PriceRule(property_id=home.id, name="High season", start_date=today + timedelta(days=60), end_date=today + timedelta(days=120), nightly_price=Decimal(230)))  # fmt: skip

    people = [
        ("Maya Example", "maya@example.com", "15550100001"),
        ("Oliver Sample", "oliver@example.com", "15550100002"),
        ("Priya Placeholder", "priya@example.com", "15550100003"),
        ("Tomás Demo", "tomas@example.com", "15550100004"),
    ]
    guests = [Guest(full_name=name, email=email, phone=phone) for name, email, phone in people]
    session.add_all(guests)
    session.flush()

    # Start day, nights, guest, party size, total, source. One stay is in progress today.
    stays = [
        (-82, 5, 0, 4, 960, "airbnb"), (-70, 6, 1, 2, 1140, "airbnb"), (-55, 4, 2, 5, 780, "direct"),
        (-46, 7, 3, 6, 1320, "airbnb"), (-33, 5, 0, 3, 960, "airbnb"), (-24, 6, 1, 4, 1140, "airbnb"),
        (-13, 4, 2, 2, 780, "direct"), (-1, 4, 0, 4, 780, "airbnb"), (5, 5, 1, 5, 960, "airbnb"),
        (12, 4, 2, 3, 780, "direct"), (33, 7, 3, 6, 1320, "airbnb"),
    ]  # fmt: skip
    created = []
    for start, nights, guest, party, total, source in stays:
        arrival = today + timedelta(days=start)
        booking = create_booking(
            session, home, check_in=arrival, check_out=arrival + timedelta(days=nights), guest_id=guests[guest].id,
            guests_count=party, total_amount=Decimal(total), source=source, actor="demo",
        )  # fmt: skip
        if start < 0:
            booking.checked_in_at = utc_now() + timedelta(days=start)
        if start + nights <= 0:
            booking.checked_out_at = utc_now() + timedelta(days=start + nights)
        created.append(booking)
    create_booking(
        session, home, check_in=today + timedelta(days=22), check_out=today + timedelta(days=24),
        status="blocked", notes="Owner's stay", actor="demo",
    )  # fmt: skip

    session.query(HousekeepingTask).filter(HousekeepingTask.scheduled_for < today).update(
        {"status": "done", "assignee": "Demo cleaner"}
    )

    expenses = [
        (-80, "cleaning", 60, "Turnover clean"), (-64, "cleaning", 60, "Turnover clean"),
        (-60, "utilities", 145, "Electricity and water"), (-50, "cleaning", 60, "Turnover clean"),
        (-39, "cleaning", 60, "Turnover clean"), (-30, "utilities", 152, "Electricity and water"),
        (-28, "supplies", 84, "Linen and toiletries"), (-18, "maintenance", 120, "Boiler service"),
        (-9, "cleaning", 60, "Turnover clean"), (-3, "utilities", 149, "Electricity and water"),
    ]  # fmt: skip
    session.add_all(
        FinancialEntry(property_id=home.id, kind="expense", category=category, amount=Decimal(amount),
                       occurred_on=today + timedelta(days=day), description=description)
        for day, category, amount, description in expenses
    )  # fmt: skip
    stock = [
        ("Bath towels", "linen", "pieces", 18, 12), ("Bed linen sets", "linen", "sets", 5, 6),
        ("Toilet paper", "supplies", "rolls", 9, 12), ("Coffee capsules", "supplies", "pieces", 60, 30),
        ("Dishwasher tablets", "supplies", "pieces", 40, 15), ("Hand soap", "supplies", "bottles", 4, 3),
    ]  # fmt: skip
    session.add_all(
        InventoryItem(property_id=home.id, name=n, category=c, unit=u, quantity=q, reorder_level=r)
        for n, c, u, q, r in stock
    )
    session.add_all([
        MaintenanceRequest(property_id=home.id, title="Terrace light flickers", priority="normal"),
        MaintenanceRequest(property_id=home.id, title="Annual air conditioning service", priority="low", status="in_progress", vendor="Demo Cooling"),
        Review(property_id=home.id, guest_name="Oliver Sample", rating=5, body="Wonderful terrace and a very smooth check-in. We would stay again.", reviewed_on=today - timedelta(days=16)),
        Review(property_id=home.id, guest_name="Priya Placeholder", rating=3, body="Great location, but the hot water ran out twice.", reviewed_on=today - timedelta(days=8)),
    ])  # fmt: skip

    staying = Conversation(
        property_id=home.id, guest_id=guests[0].id, booking_id=created[7].id, channel="manual",
        display_name=guests[0].full_name, guest_verified=True,
    )  # fmt: skip
    enquiry = Conversation(property_id=home.id, channel="manual", display_name="Sam Enquirer")
    session.add_all([staying, enquiry])
    session.flush()
    # Unanswered on purpose: the worker writes draft replies when it starts.
    add_message(session, staying, direction="inbound", status="received", body="Hi! What is the Wi-Fi password please?")
    arrival = today + timedelta(days=45)
    add_message(
        session, enquiry, direction="inbound", status="received",
        body=f"Hello, we would like to book from {arrival} to {arrival + timedelta(days=4)} for 4 guests. Is it available?",
    )  # fmt: skip
    session.commit()
    return True


if __name__ == "__main__":
    if get_settings().seed_demo_data:
        with SessionLocal() as session:
            print("Demo data loaded" if seed(session) else "Demo data skipped: the database already has a property")
