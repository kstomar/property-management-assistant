"""Each test covers one problem found in the first code review."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents import runner
from app.agents.understanding import classify, is_urgent, wants_action
from app.config import get_settings
from app.database import SessionLocal
from app.integrations import google_calendar
from app.integrations.ical import parse_calendar
from app.integrations.whatsapp import IncomingMessage, parse_webhook
from app.main import app
from app.models import (
    Booking,
    CalendarConflict,
    CalendarFeed,
    Conversation,
    FinancialEntry,
    Guest,
    HousekeepingTask,
    MaintenanceRequest,
    Message,
    PriceRule,
    Property,
    Review,
)
from app.redis_client import get_redis
from app.services.approvals import decide, request_approval
from app.services.automation import create_due_messages
from app.services.bookings import create_booking
from app.services.calendar_sync import sync_feed
from app.services.common import DomainError, utc_now
from app.services.guest_access import access_denial_reason
from app.services.inbound import receive_whatsapp
from app.services.messaging import add_message, conversation_for_booking
from app.services.pricing import suggest_prices


def calendar(*events) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Test//EN"]
    for uid, start, end, summary in events:
        lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{end:%Y%m%d}",
                  f"SUMMARY:{summary}", "END:VEVENT"]  # fmt: skip
    return "\r\n".join([*lines, "END:VCALENDAR", ""])


@pytest.fixture
def sync(session, feed):
    return lambda *events: sync_feed(session, feed, lambda _: calendar(*events))


def ask_as_guest(session, conversation, text):
    inbound = add_message(session, conversation, direction="inbound", status="received", body=text)
    reply = runner.answer_guest(session, inbound)
    session.commit()
    return reply


def whatsapp_conversation(session, booking, address="15550100001", guest_id=None) -> Conversation:
    conversation = Conversation(
        property_id=booking.property_id, booking_id=booking.id, guest_id=guest_id or booking.guest_id,
        channel="whatsapp", contact_address=address, guest_verified=True,
    )  # fmt: skip
    session.add(conversation)
    session.commit()
    return conversation


# Safety and privacy


def test_changing_the_guest_of_a_booking_ends_access_for_the_old_guest(client, session, stay, verified):
    other = client.post("/api/guests", json={"full_name": "New Guest", "phone": "15550100077"}).json()
    assert access_denial_reason(session, verified) is None
    assert client.patch(f"/api/bookings/{stay.id}", json={"guest_id": other["id"]}).status_code == 200
    session.expire_all()
    assert verified.guest_verified is False and access_denial_reason(session, verified)
    assert conversation_for_booking(session, stay).id != verified.id


def test_changing_a_phone_number_ends_access_for_the_old_number(client, session, stay, monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_phone_number_id", "1")
    monkeypatch.setattr(get_settings(), "whatsapp_access_token", "token")
    old = whatsapp_conversation(session, stay)
    data = {"full_name": "Maya Example", "phone": "15550100088", "email": "maya@example.com"}
    assert client.put(f"/api/guests/{stay.guest_id}", json=data).status_code == 200
    session.expire_all()
    assert old.guest_verified is False
    assert conversation_for_booking(session, stay).contact_address == "15550100088"


def test_deleting_a_guest_ends_their_access(client, session, stay, verified):
    client.delete(f"/api/guests/{stay.guest_id}")
    session.expire_all()
    assert verified.guest_verified is False


def test_recording_the_guest_of_an_imported_booking_keeps_access(client, session, home, today):
    booking = create_booking(session, home, check_in=today, check_out=today + timedelta(days=2), actor="test")
    session.commit()
    data = {"property_id": home.id, "display_name": "Ana", "booking_id": booking.id, "guest_verified": True}
    conversation = client.post("/api/conversations", json=data).json()
    guest = client.post("/api/guests", json={"full_name": "Ana"}).json()
    client.patch(f"/api/bookings/{booking.id}", json={"guest_id": guest["id"]})
    record = session.get(Conversation, conversation["id"], populate_existing=True)
    assert record.guest_verified is True and record.guest_id == guest["id"]


def test_whatsapp_message_never_joins_another_numbers_conversation(session, stay):
    other = whatsapp_conversation(session, stay, address="15559990000")
    assert receive_whatsapp(session, IncomingMessage("wamid.5", "15550100001", "Maya", "Hello"))
    assert session.query(Message).filter_by(conversation_id=other.id).count() == 0
    message = session.query(Message).one()
    assert session.get(Conversation, message.conversation_id).contact_address == "15550100001"


@pytest.mark.parametrize("text", [
    "There is a fire in the kitchen", "I can smell gas", "Smoke is coming from the oven", "We are locked out!",
    "We can’t get in", "The bathroom is flooding", "Sparks from the socket", "The oven is smoking",
])  # fmt: skip
def test_urgent_messages_always_reach_the_owner(client, session, home, stranger, text):
    home.auto_send_enabled, stranger.channel = True, "whatsapp"
    session.commit()
    assert classify(text, "guest") == "maintenance"
    reply = ask_as_guest(session, stranger, text)
    assert reply.status == "queued" and "emergency services" in reply.body
    assert session.query(MaintenanceRequest).one().title.startswith("Unverified sender")
    assert client.get(f"/api/overview?property_id={home.id}").json()["attention"]["urgent_maintenance"] == 1


@pytest.mark.parametrize("text", [
    "Is there a fireplace?", "Do you have a smoke detector?", "Can we smoke on the terrace?", "Is there a fire pit",
    "Is there a gas station nearby?", "Is smoking allowed?", "I could not get in touch with you", "Las Vegas looks great",
])  # fmt: skip
def test_ordinary_questions_are_not_urgent(text):
    assert not is_urgent(text)


def test_fault_from_an_unknown_sender_waits_for_the_owner(session, home, stranger):
    home.auto_send_enabled, stranger.channel = True, "whatsapp"
    session.commit()
    assert ask_as_guest(session, stranger, "The oven is broken").status == "draft"


def test_locked_out_guest_gets_the_code_placeholder_only_when_verified(session, verified, stranger):
    assert "{{access_code}}" in ask_as_guest(session, verified, "We are locked out").body
    assert "{{" not in ask_as_guest(session, stranger, "We are locked out").body


def test_failed_and_unanswered_messages_are_shown(client, session, home, verified, stranger):
    add_message(session, verified, direction="outbound", status="failed", body="Code")
    add_message(session, stranger, direction="inbound", status="received", body="Hello?")
    session.commit()
    attention = client.get(f"/api/overview?property_id={home.id}").json()["attention"]
    assert (attention["failed_messages"], attention["unanswered"]) == (1, 1)
    rows = {row["id"]: row for row in client.get(f"/api/conversations?property_id={home.id}").json()}
    assert rows[verified.id]["failed"] == 1 and rows[stranger.id]["unanswered"] == 1


def test_strangers_cannot_lock_the_owner_out(client):
    correct = {"email": get_settings().owner_email, "password": get_settings().owner_password}
    with TestClient(app) as attacker:
        codes = [attacker.post("/api/auth/login", json=correct | {"password": "wrong"}).status_code for _ in range(12)]
        assert codes[-1] == 429
        assert attacker.post("/api/auth/login", json=correct).status_code == 429
    assert client.post("/api/auth/login", json=correct).status_code == 200


def test_known_device_has_its_own_limit_and_no_access(client):
    wrong = {"email": get_settings().owner_email, "password": "wrong"}
    codes = [client.post("/api/auth/login", json=wrong).status_code for _ in range(11)]
    assert codes[-1] == 429
    with TestClient(app, cookies={"owner_session": client.cookies["known_device"]}) as other:
        assert other.get("/api/properties").status_code == 401


# Bookings and calendars


def test_reservation_moved_onto_taken_dates_keeps_the_calendar_working(session, sync, feed, home, today):
    start = today + timedelta(days=5)
    sync(("a", start, start + timedelta(days=2), "Reserved"))
    create_booking(session, home, check_in=start + timedelta(days=5), check_out=start + timedelta(days=8), actor="test")
    session.commit()
    moved = ("a", start + timedelta(days=5), start + timedelta(days=7), "Reserved")
    later = ("b", start + timedelta(days=20), start + timedelta(days=22), "Reserved")
    assert sync(moved, later) == {"imported": 1, "cancelled": 0, "conflicts": 1}
    assert feed.last_error is None and session.query(CalendarConflict).count() == 1
    assert session.query(Booking).filter_by(external_uid="a").one().check_in == start


def test_reservations_can_swap_dates(session, sync, today):
    first, second = today + timedelta(days=5), today + timedelta(days=8)
    sync(("a", first, second, "Reserved"), ("b", second, second + timedelta(days=3), "Reserved"))
    result = sync(("a", second, second + timedelta(days=3), "Reserved"), ("b", second + timedelta(days=3), second + timedelta(days=6), "Reserved"))
    assert result["conflicts"] == 0


def test_stay_shortened_to_end_today_is_kept(session, sync, today):
    start = today - timedelta(days=3)
    sync(("a", start, today + timedelta(days=2), "Reserved"))
    booking = session.query(Booking).one()
    booking.total_amount = Decimal(300)
    session.commit()
    assert sync(("a", start, today, "Reserved"))["cancelled"] == 0
    session.expire_all()
    assert (booking.status, booking.check_out) == ("confirmed", today)
    assert session.query(HousekeepingTask).one().scheduled_for == today


def event(*lines) -> str:
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x", "BEGIN:VEVENT", "UID:1", *lines, "SUMMARY:Blocked",
                        "END:VEVENT", "END:VCALENDAR", ""])  # fmt: skip


def test_duration_and_repeating_events_block_every_night():
    start = date.today() + timedelta(days=10)
    long = parse_calendar(event(f"DTSTART;VALUE=DATE:{start:%Y%m%d}", "DURATION:P5D"), "UTC")
    assert [(item.check_in, item.check_out) for item in long] == [(start, start + timedelta(days=5))]
    skipped = start + timedelta(days=7)
    for until in (f"{start + timedelta(days=21):%Y%m%d}", f"{start + timedelta(days=21):%Y%m%d}T235959Z"):
        weekly = parse_calendar(
            event(f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{start + timedelta(days=2):%Y%m%d}",
                  f"RRULE:FREQ=WEEKLY;UNTIL={until}", f"EXDATE;VALUE=DATE:{skipped:%Y%m%d}"), "UTC")  # fmt: skip
        assert [item.check_in for item in weekly] == [start + timedelta(days=offset) for offset in (0, 14, 21)]
        assert len({item.uid for item in weekly}) == 3
    endless = parse_calendar(event(f"DTSTART;VALUE=DATE:{start:%Y%m%d}", "RRULE:FREQ=MONTHLY"), "UTC")
    assert 20 < len(endless) < 26


def test_one_changed_date_of_a_repeating_event():
    start = date.today() + timedelta(days=10)
    moved, target = start + timedelta(days=7), start + timedelta(days=9)
    text = event(f"DTSTART;VALUE=DATE:{start:%Y%m%d}", "RRULE:FREQ=WEEKLY;COUNT=2").replace("END:VCALENDAR", "\r\n".join([
        "BEGIN:VEVENT", "UID:1", f"RECURRENCE-ID;VALUE=DATE:{moved:%Y%m%d}", f"DTSTART;VALUE=DATE:{target:%Y%m%d}",
        "SUMMARY:Blocked", "END:VEVENT", "END:VCALENDAR"]))  # fmt: skip
    assert sorted(item.check_in for item in parse_calendar(text, "UTC")) == [start, target]


def test_approving_the_next_stay_keeps_access_for_the_current_one(session, home, verified, stay, today):
    request = request_approval(
        session, property_id=home.id, kind="create_booking", summary="s", requested_by="booking_assistant",
        conversation_id=verified.id,
        payload={"check_in": str(today + timedelta(days=30)), "check_out": str(today + timedelta(days=33)), "guests": 2, "total": "350"},
    )  # fmt: skip
    decide(session, request.id, True)
    session.commit()
    session.expire_all()
    assert verified.booking_id == stay.id and access_denial_reason(session, verified) is None
    assert session.query(Booking).filter(Booking.id != stay.id).one().guest_id == stay.guest_id


def test_only_one_import_of_a_calendar_runs_at_a_time(session, feed):
    lock = get_redis().lock(f"calendar-sync:{feed.id}", timeout=30)
    lock.acquire()
    with pytest.raises(DomainError):
        sync_feed(session, feed, lambda _: calendar(), wait_seconds=0)
    lock.release()
    assert sync_feed(session, feed, lambda _: calendar())["conflicts"] == 0


def test_calendar_can_be_disconnected_and_added_again(session, sync, feed, home, today):
    item = ("a", today + timedelta(days=5), today + timedelta(days=8), "Reserved")
    sync(item)
    booking_id = session.query(Booking).one().id
    session.delete(feed)
    session.commit()
    session.expire_all()
    again = CalendarFeed(property_id=home.id, name="Airbnb", source="airbnb", url="https://example.com/x.ics")
    session.add(again)
    session.commit()
    assert sync_feed(session, again, lambda _: calendar(item))["conflicts"] == 0
    booking = session.query(Booking).one()
    assert (booking.id, booking.calendar_feed_id) == (booking_id, again.id)


def test_booking_com_events_become_stays_and_the_owner_can_correct_them(client, session, sync, feed, today):
    feed.source = "booking_com"
    session.commit()
    item = ("a", today + timedelta(days=5), today + timedelta(days=8), "CLOSED - Not available")
    sync(item)
    booking = session.query(Booking).one()
    assert booking.status == "confirmed" and session.query(HousekeepingTask).count() == 1
    assert client.patch(f"/api/bookings/{booking.id}", json={"status": "blocked"}).status_code == 200
    sync(item)
    session.expire_all()
    assert booking.status == "blocked" and session.query(HousekeepingTask).one().status == "cancelled"


def test_airbnb_block_can_become_a_stay_but_a_reservation_stays_one(client, session, sync, today):
    block = ("a", today + timedelta(days=5), today + timedelta(days=8), "Airbnb (Not available)")
    stay = ("b", today + timedelta(days=9), today + timedelta(days=12), "Reserved")
    sync(block, stay)
    first, second = session.query(Booking).order_by(Booking.check_in)
    assert client.patch(f"/api/bookings/{first.id}", json={"status": "confirmed"}).status_code == 200
    assert client.patch(f"/api/bookings/{second.id}", json={"status": "blocked"}).status_code == 409
    sync(block, stay)
    session.expire_all()
    assert first.status == "confirmed"


def test_unclear_overlap_is_a_conflict_unless_the_dates_match(session, sync, feed, stay):
    feed.source = "booking_com"
    session.commit()
    title = "CLOSED - Not available"
    assert sync(("a", stay.check_in, stay.check_out, title))["conflicts"] == 0
    assert sync(("a", stay.check_in, stay.check_out - timedelta(days=1), title))["conflicts"] == 1


def test_editing_a_booking_keeps_the_owners_changes_to_its_clean(client, session, home, today):
    booking = create_booking(session, home, check_in=today + timedelta(days=5), check_out=today + timedelta(days=8), actor="test")
    session.commit()
    task = session.query(HousekeepingTask).one()
    task.scheduled_for = today + timedelta(days=9)
    session.commit()
    client.patch(f"/api/bookings/{booking.id}", json={"notes": "Late arrival"})
    session.expire_all()
    assert task.scheduled_for == today + timedelta(days=9)
    task.status = "cancelled"
    session.commit()
    client.patch(f"/api/bookings/{booking.id}", json={"check_out": str(today + timedelta(days=10)), "total_amount": "90"})
    session.expire_all()
    assert task.status == "cancelled" and session.query(FinancialEntry).one().amount == 90


def test_price_suggestions_never_move_a_night_the_wrong_way(session, home, today):
    session.add(PriceRule(property_id=home.id, name="Festival", start_date=today + timedelta(days=2), end_date=today + timedelta(days=3), nightly_price=200))
    session.commit()
    session.refresh(home)
    first_week = [item for item in suggest_prices(session, home, today) if item["start_date"] < str(today + timedelta(days=7))]
    assert [(item["current_price"], item["suggested_price"]) for item in first_week] == [
        ("100.00", "90.00"), ("200.00", "180.00"), ("100.00", "90.00"),
    ]  # fmt: skip
    assert first_week[0]["end_date"] == str(today + timedelta(days=1))


# Google Calendar


@pytest.fixture
def google(session, home, monkeypatch):
    """Record requests. A handler may change the status code or act during a request."""
    calls, state = [], {"on_request": lambda request: 200}

    def handle(request):
        calls.append((request.method, request.url.path.split("/")[4]))
        return httpx.Response(state["on_request"](request), json={})

    monkeypatch.setattr(get_settings(), "google_service_account_base64", "set")
    monkeypatch.setattr(google_calendar, "_access_token", lambda _: "token")
    home.google_calendar_id = "first"
    session.commit()
    state["calls"] = calls
    state["run"] = lambda: google_calendar.push_pending(session, httpx.Client(transport=httpx.MockTransport(handle)))
    return state


def test_one_bad_google_calendar_does_not_block_other_properties(client, session, home, stay, google):
    columns = {column.name: getattr(home, column.name) for column in Property.__table__.columns}
    other = Property(**columns | {"id": None, "calendar_export_token": "other", "google_calendar_id": "second"})
    session.add(other)
    session.flush()
    booking = Booking(property_id=other.id, check_in=stay.check_in, check_out=stay.check_out)
    session.add(booking)
    session.commit()
    google["on_request"] = lambda request: 404 if "/first/" in request.url.path else 200
    assert google["run"]() == 1
    session.expire_all()
    assert (stay.google_sync_pending, booking.google_sync_pending) == (True, False)
    assert "shared it" in home.google_calendar_error and other.google_calendar_error is None
    assert client.get(f"/api/overview?property_id={home.id}").json()["attention"]["google_calendar_errors"] == 1
    google["on_request"] = lambda request: 200
    google["run"]()
    session.expire_all()
    assert home.google_calendar_error is None


def test_edit_made_while_sending_to_google_is_sent_next_time(session, stay, google):
    booking_id, new_end = stay.id, stay.check_out + timedelta(days=1)

    def edit(_request):
        with SessionLocal() as other:
            record = other.get(Booking, booking_id)
            record.check_out, record.google_sync_pending = new_end, True
            other.commit()
        return 200

    google["on_request"] = edit
    google["run"]()
    session.expire_all()
    assert stay.google_sync_pending is True
    google["on_request"] = lambda request: 200
    google["run"]()
    session.expire_all()
    assert stay.google_sync_pending is False


def test_changing_the_google_calendar_moves_the_events(client, session, home, stay, google):
    google["run"]()
    assert client.patch(f"/api/properties/{home.id}", json={"google_calendar_id": "second"}).status_code == 200
    google["calls"].clear()
    google["run"]()
    assert google["calls"] == [("DELETE", "first"), ("PUT", "second")]
    assert client.patch(f"/api/properties/{home.id}", json={"google_calendar_id": "  "}).json()["google_calendar_id"] is None
    google["calls"].clear()
    google["run"]()
    assert google["calls"] == [("DELETE", "second")]
    assert google["run"]() == 0


# Messages and daily use


def test_long_guest_request_does_not_break_the_housekeeping_page(client, session, home, verified):
    text = "Could we please have fresh towels, " + "and extra pillows " * 20
    ask_as_guest(session, verified, text)
    rows = client.get(f"/api/housekeeping?property_id={home.id}")
    assert rows.status_code == 200
    assert len(rows.json()[0]["title"]) <= 120 and rows.json()[0]["notes"].count("pillows") == 20


def test_stored_values_over_a_limit_can_still_be_read(client, session, home, today):
    session.add(HousekeepingTask(property_id=home.id, title="x" * 200, scheduled_for=today))
    session.commit()
    assert client.get(f"/api/housekeeping?property_id={home.id}").status_code == 200


def test_blank_guest_name_does_not_stop_scheduled_messages(session, home, today):
    now = datetime.combine(today, datetime.min.time(), UTC) + timedelta(hours=12)
    for offset, name in ((3, " "), (6, "Ana Example")):
        guest = Guest(full_name=name)
        session.add(guest)
        session.flush()
        create_booking(session, home, check_in=today + timedelta(days=offset), check_out=today + timedelta(days=offset + 2), guest_id=guest.id, actor="test")
    session.commit()
    assert create_due_messages(session, now) == 2
    contact = {"contacts": [{"wa_id": "1", "profile": {"name": " "}}], "messages": [{"id": "a", "from": "1", "type": "text", "text": {"body": "x"}}]}
    assert parse_webhook({"entry": [{"changes": [{"value": contact}]}]})[0].name == "Guest"


def test_one_failing_booking_does_not_stop_messages_for_others(session, home, today, monkeypatch):
    from app.services import automation

    original = automation.welcome_message
    for offset, name in ((3, "Bad"), (6, "Good")):
        guest = Guest(full_name=name)
        session.add(guest)
        session.flush()
        create_booking(session, home, check_in=today + timedelta(days=offset), check_out=today + timedelta(days=offset + 2), guest_id=guest.id, actor="test")
    session.commit()

    def fail_once(property_record, booking):
        if booking.guest.full_name == "Bad":
            raise ValueError
        return original(property_record, booking)

    monkeypatch.setattr(automation, "welcome_message", fail_once)
    assert create_due_messages(session, datetime.combine(today, datetime.min.time(), UTC) + timedelta(hours=12)) == 1


def test_checkout_message_waits_for_the_day_and_for_arrival(session, home, stay):
    stay.check_in, stay.check_out = date(2030, 5, 10), date(2030, 5, 11)
    session.commit()

    def checkout_sent(day, hour):
        create_due_messages(session, datetime(2030, 5, day, hour, tzinfo=UTC))
        return session.query(Message).filter(Message.automation_key.like("checkout:%")).count()

    assert [checkout_sent(10, 1), checkout_sent(10, 12), checkout_sent(10, 16)] == [0, 0, 1]
    stay.check_in, stay.check_out = date(2030, 5, 20), date(2030, 5, 24)
    session.commit()
    assert [checkout_sent(23, 1), checkout_sent(23, 11)] == [1, 2]


@pytest.mark.parametrize(("text", "agent"), [
    ("List open maintenance requests", "maintenance"), ("Report a broken dishwasher", "maintenance"),
    ("Draft a response to the latest review", "review_response"), ("Suggest pricing adjustments", "revenue_analysis"),
    ("Show me the monthly report", "revenue_analysis"), ("How is occupancy this month?", "revenue_analysis"),
])  # fmt: skip
def test_owner_messages_reach_the_right_agent(text, agent):
    assert classify(text, "owner") == agent


def test_owner_questions_create_no_records(session, home):
    for text in ("Is anything broken?", "List open maintenance requests", "Is a clean scheduled for 5 May?", "What price changes would you suggest?"):
        assert wants_action(text, "owner") is False
        runner.ask_owner_assistant(session, home, text, [])
    assert session.query(MaintenanceRequest).count() == session.query(HousekeepingTask).count() == 0
    runner.ask_owner_assistant(session, home, "Report a broken dishwasher", [])
    runner.ask_owner_assistant(session, home, "Can you schedule a clean for 5 May?", [])
    assert session.query(MaintenanceRequest).count() == session.query(HousekeepingTask).count() == 1


@pytest.mark.parametrize("text", [
    "We had a great time", "We feel at home", "The carpet is lovely", "We loved the beach, thank you!", "The place was very clean, thanks",
])  # fmt: skip
def test_small_talk_is_never_answered_automatically(session, home, verified, text):
    home.auto_send_enabled, verified.channel = True, "whatsapp"
    session.commit()
    assert ask_as_guest(session, verified, text).status == "draft"
    assert session.query(HousekeepingTask).count() == 0


def test_very_long_stay_gets_a_reply(session, stranger, today):
    reply = ask_as_guest(session, stranger, f"Can we book {today + timedelta(days=5)} to {today + timedelta(days=500)} for 2 guests?")
    assert "at most 365 nights" in reply.body


def test_assistant_keeps_responses_the_owner_wrote(client, session, home):
    for name, day, response in (("Old Guest", 1, ""), ("Newer Guest", 5, ""), ("Latest Guest", 9, "My own words")):
        data = {"property_id": home.id, "guest_name": name, "rating": 5, "reviewed_on": f"2030-01-0{day}", "response": response}
        assert client.post("/api/reviews", json=data).status_code == 201
    session.add(Review(property_id=home.id, guest_name="Imported", rating=5, reviewed_on=date(2030, 2, 1), response="Kept"))
    session.commit()
    runner.ask_owner_assistant(session, home, "Draft a response to the latest review", [])
    session.commit()
    saved = {review.guest_name: review.response for review in session.query(Review)}
    assert saved["Latest Guest"] == "My own words" and saved["Imported"] == "Kept"
    assert saved["Newer Guest"] and not saved["Old Guest"]


def test_guest_moving_to_a_second_stay_keeps_writing_about_the_open_one(session, home, stay):
    stay.checked_out_at = utc_now()
    following = create_booking(session, home, check_in=stay.check_out, check_out=stay.check_out + timedelta(days=2), guest_id=stay.guest_id, actor="test")
    session.commit()
    receive_whatsapp(session, IncomingMessage("wamid.7", "15550100001", "Maya", "Hi"))
    assert session.query(Conversation).one().booking_id == following.id
