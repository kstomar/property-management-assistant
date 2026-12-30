from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.database import SessionLocal
from app.models import ApprovalRequest, Booking, FinancialEntry, HousekeepingTask, PriceRule, Property
from app.services.approvals import request_approval
from app.services.availability import check_availability
from app.services.bookings import create_booking
from app.services.common import DomainError, utc_now
from app.services.pricing import quote, suggest_prices


def test_manual_booking_creates_task_and_income_and_cancel_reverses_them(client, session, home, today):
    data = {"property_id": home.id, "check_in": str(today + timedelta(days=10)), "check_out": str(today + timedelta(days=13)),
            "guests_count": 2, "total_amount": "350.00"}  # fmt: skip
    booking = client.post("/api/bookings", json=data)
    assert booking.status_code == 201
    task, entry = session.query(HousekeepingTask).one(), session.query(FinancialEntry).one()
    assert (task.scheduled_for, task.checklist) == (today + timedelta(days=13), ["Change linen"])
    assert (entry.amount, entry.kind) == (Decimal("350.00"), "income")
    assert client.patch(f"/api/finances/{entry.id}", json={"amount": "1"}).status_code == 409

    url = f"/api/bookings/{booking.json()['id']}"
    changed = client.patch(url, json={"check_out": str(today + timedelta(days=14)), "total_amount": "400"})
    assert changed.status_code == 200
    session.expire_all()
    assert session.query(HousekeepingTask).one().scheduled_for == today + timedelta(days=14)
    assert session.query(FinancialEntry).one().amount == 400

    assert client.post(f"{url}/cancel").json()["status"] == "cancelled"
    session.expire_all()
    assert session.query(FinancialEntry).count() == 0
    assert session.query(HousekeepingTask).one().status == "cancelled"
    assert client.post("/api/bookings", json=data).status_code == 201


def test_overlap_is_refused_but_same_day_turnover_is_allowed(client, home, stay):
    base = {"property_id": home.id}
    overlap = base | {"check_in": str(stay.check_in), "check_out": str(stay.check_out)}
    assert client.post("/api/bookings", json=overlap).status_code == 409
    follow = base | {"check_in": str(stay.check_out), "check_out": str(stay.check_out + timedelta(days=2))}
    second = client.post("/api/bookings", json=follow)
    assert second.status_code == 201
    moved = client.patch(f"/api/bookings/{second.json()['id']}", json={"check_in": str(stay.check_in)})
    assert moved.status_code == 409


def test_simultaneous_bookings_cannot_both_succeed(home, today):
    def book(_):
        with SessionLocal() as session:
            try:
                create_booking(session, session.get(Property, home.id), check_in=today + timedelta(days=20),
                               check_out=today + timedelta(days=22), actor="test")  # fmt: skip
                session.commit()
                return True
            except DomainError:
                return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(book, range(8))) == 1


def test_check_in_and_check_out(client, stay):
    url = f"/api/bookings/{stay.id}"
    assert client.post(f"{url}/check-out").status_code == 409
    assert client.post(f"{url}/check-in").json()["checked_in_at"]
    assert client.post(f"{url}/check-out").json()["checked_out_at"]
    assert client.post(f"{url}/check-out").status_code == 409


def test_availability_explains_each_refusal(session, home, stay, today):
    def reasons(start, end, guests=1):
        return check_availability(session, home, today + timedelta(days=start), today + timedelta(days=end), guests).reasons

    assert reasons(10, 13) == []
    assert "not free" in reasons(1, 4)[0]
    assert "minimum stay" in reasons(10, 11)[0]
    assert "at most 6" in reasons(10, 13, 7)[0]
    assert "past" in reasons(-20, -15)[0]


def test_old_calendar_is_reported(session, home, feed, today):
    def current():
        return check_availability(session, home, today + timedelta(days=9), today + timedelta(days=12)).calendars_current

    assert current() is False
    feed.last_synced_at = utc_now()
    session.commit()
    assert current() is True


def test_quote_uses_the_newest_approved_price(session, home):
    start = date(2030, 6, 1)
    for price in (150, 120):
        session.add(PriceRule(property_id=home.id, name="r", start_date=date(2030, 6, 2), end_date=date(2030, 6, 3), nightly_price=price))
        session.flush()
    session.commit()
    session.refresh(home)
    result = quote(home, start, date(2030, 6, 5))
    assert [price for _, price in result.nightly_prices] == [100, 120, 120, 100]
    assert result.total == 490


def test_price_suggestions_change_nothing_and_respect_limits(session, home):
    home.minimum_nightly_price = Decimal(95)
    session.commit()
    suggestions = suggest_prices(session, home)
    assert suggestions and all(item["suggested_price"] == "95.00" for item in suggestions)
    assert session.query(PriceRule).count() == 0


def _booking_request(session, home, today) -> ApprovalRequest:
    request = request_approval(
        session, property_id=home.id, kind="create_booking", summary="s", requested_by="booking_assistant",
        payload={"check_in": str(today + timedelta(days=30)), "check_out": str(today + timedelta(days=33)), "guests": 2, "total": "350"},
    )  # fmt: skip
    session.commit()
    return request


def test_booking_request_needs_approval_and_works_once(client, session, home, today):
    url = f"/api/approvals/{_booking_request(session, home, today).id}/decision"
    assert session.query(Booking).count() == 0
    assert client.post(url, json={"approve": True}).json()["status"] == "approved"
    assert session.query(Booking).count() == 1
    assert client.post(url, json={"approve": True}).status_code == 409


def test_approval_checks_dates_again(client, session, home, today):
    request = _booking_request(session, home, today)
    create_booking(session, home, check_in=today + timedelta(days=31), check_out=today + timedelta(days=32), actor="test")
    session.commit()
    assert client.post(f"/api/approvals/{request.id}/decision", json={"approve": True}).status_code == 409
    session.expire_all()
    assert session.get(ApprovalRequest, request.id).status == "pending"


@pytest.mark.parametrize(("price", "code", "rules"), [("150", 200, 1), ("999", 422, 0)])
def test_price_change_applies_only_after_approval(client, session, home, price, code, rules):
    request = request_approval(
        session, property_id=home.id, kind="price_change", summary="s", requested_by="revenue_analysis",
        payload={"start_date": "2030-01-01", "end_date": "2030-01-07", "price": price},
    )  # fmt: skip
    session.commit()
    assert client.post(f"/api/approvals/{request.id}/decision", json={"approve": True}).status_code == code
    assert session.query(PriceRule).count() == rules


def test_refund_approval_records_a_decision_only(client, session, stay):
    request = client.post("/api/refund-requests", json={"booking_id": stay.id, "amount": "40", "reason": "Cold water"}).json()
    decided = client.post(f"/api/approvals/{request['id']}/decision", json={"approve": True}).json()
    assert "No money was moved" in decided["result"]
    assert session.query(FinancialEntry).count() == 0
