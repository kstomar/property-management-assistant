from datetime import timedelta

import pytest

from app.integrations.ical import parse_calendar
from app.models import AuditLog, Booking, CalendarConflict
from app.services.bookings import create_booking
from app.services.calendar_sync import sync_feed


def calendar(*events) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Test//EN"]
    for uid, start, end, summary in events:
        lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{end:%Y%m%d}",
                  f"SUMMARY:{summary}", "END:VEVENT"]  # fmt: skip
    return "\r\n".join([*lines, "END:VCALENDAR", ""])


@pytest.fixture
def sync(session, feed):
    return lambda *events: sync_feed(session, feed, lambda _: calendar(*events))


def test_import_update_and_cancel(session, sync, today):
    start, end = today + timedelta(days=5), today + timedelta(days=8)
    assert sync(("a", start, end, "Reserved"), ("b", end, end + timedelta(days=1), "Airbnb (Not available)"))["imported"] == 2
    assert [b.status for b in session.query(Booking).order_by(Booking.check_in)] == ["confirmed", "blocked"]
    sync(("a", start, end - timedelta(days=1), "Reserved"))
    first, second = session.query(Booking).order_by(Booking.check_in)
    assert first.check_out == end - timedelta(days=1)
    assert second.status == "cancelled"
    sync(("a", start, end, "Reserved"))
    assert session.query(Booking).count() == 2


def test_overlap_becomes_a_conflict_until_it_is_resolved(session, sync, home, today):
    start, end = today + timedelta(days=5), today + timedelta(days=8)
    manual = create_booking(session, home, check_in=start, check_out=end, actor="test")
    session.commit()
    event = ("a", start + timedelta(days=1), end + timedelta(days=1), "Reserved")
    assert sync(event)["conflicts"] == 1
    assert sync(event)["conflicts"] == 1
    assert session.query(CalendarConflict).count() == 1
    manual.status = "cancelled"
    session.commit()
    assert sync(event)["conflicts"] == 0
    assert session.query(CalendarConflict).count() == 0


def test_our_own_dates_coming_back_are_ignored(session, sync, home, today):
    start = today + timedelta(days=5)
    for offset in (0, 2):
        create_booking(session, home, check_in=start + timedelta(days=offset), check_out=start + timedelta(days=offset + 2), actor="test")
    session.commit()
    assert sync(("x", start, start + timedelta(days=4), "Airbnb (Not available)"))["conflicts"] == 0
    assert session.query(Booking).count() == 2


@pytest.mark.parametrize("content", ["<html>Sign in</html>", "BEGIN:VCALENDAR\r\nbroken"])
def test_bad_download_changes_no_bookings(session, sync, feed, today, content):
    sync(("a", today + timedelta(days=5), today + timedelta(days=8), "Reserved"))
    sync_feed(session, feed, lambda _: content)
    assert session.query(Booking).one().status == "confirmed"
    assert feed.last_error


def test_failed_sync_does_not_record_the_private_link(session, feed):
    def fail(_):
        raise RuntimeError(feed.url)

    sync_feed(session, feed, fail)
    assert feed.url not in str([entry.details for entry in session.query(AuditLog)]) + feed.last_error


def test_event_times_use_the_property_time_zone():
    text = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x", "BEGIN:VEVENT", "UID:1", "DTSTART:20300101T233000Z",
                        "DTEND:20300104T100000Z", "SUMMARY:Stay", "END:VEVENT", "END:VCALENDAR", ""])  # fmt: skip
    event = parse_calendar(text, "Asia/Kolkata")[0]
    assert (event.check_in.isoformat(), event.check_out.isoformat()) == ("2030-01-02", "2030-01-04")


def test_synced_bookings_are_changed_on_the_platform(client, session, sync, today):
    sync(("a", today + timedelta(days=5), today + timedelta(days=8), "Reserved"))
    url = f"/api/bookings/{session.query(Booking).one().id}"
    assert client.post(f"{url}/cancel").status_code == 422
    assert client.patch(url, json={"check_out": str(today + timedelta(days=9))}).status_code == 409
    assert client.patch(url, json={"total_amount": "300"}).status_code == 200


def test_export_shows_dates_without_guest_details(anonymous, session, sync, feed, stay, today):
    sync(("a", today + timedelta(days=5), today + timedelta(days=8), "Reserved"))
    everything = anonymous.get("/api/calendar/export-token.ics").text
    assert everything.count("BEGIN:VEVENT") == 2 and "Maya" not in everything
    others = anonymous.get(f"/api/calendar/export-token.ics?exclude_feed={feed.id}").text
    assert others.count("BEGIN:VEVENT") == 1
    assert anonymous.get("/api/calendar/wrong.ics").status_code == 404
