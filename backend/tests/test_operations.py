from datetime import date

import pytest

from app import seed
from app.models import Booking, FinancialEntry, Property, Room
from app.services.reports import financial_report, occupancy_report


def test_occupancy_splits_months_and_excludes_blocks(session, home):
    session.add_all([
        Booking(property_id=home.id, check_in=date(2030, 1, 29), check_out=date(2030, 2, 3), total_amount=500),
        Booking(property_id=home.id, check_in=date(2030, 2, 10), check_out=date(2030, 2, 12), status="blocked"),
        Booking(property_id=home.id, check_in=date(2030, 2, 20), check_out=date(2030, 2, 25), status="cancelled"),
    ])  # fmt: skip
    session.commit()
    report = occupancy_report(session, home.id, date(2030, 1, 1), date(2030, 3, 1))
    january, february = report["months"]
    assert (january["booked_nights"], february["booked_nights"]) == (3, 2)
    assert february["available_nights"] == 26 and february["occupancy_percent"] == 7.7
    assert report["average_nightly_revenue"] == "100.00"


def test_financial_report(session, home):
    for kind, category, amount in (("income", "booking", 500), ("expense", "cleaning", 60), ("expense", "utilities", 40)):
        session.add(FinancialEntry(property_id=home.id, kind=kind, category=category, amount=amount, occurred_on=date(2030, 1, 5)))
    session.commit()
    report = financial_report(session, home.id, date(2030, 1, 1), date(2030, 3, 1))
    assert (report["income"], report["expenses"], report["profit"]) == ("500.00", "100.00", "400.00")
    assert [month["month"] for month in report["months"]] == ["2030-01", "2030-02"]


@pytest.mark.parametrize(("path", "data", "change"), [
    ("rooms", {"name": "Loft", "sleeps": 2}, {"sleeps": 3}),
    ("recommendations", {"name": "Museum"}, {"distance": "1 km"}),
    ("housekeeping", {"title": "Deep clean", "scheduled_for": "2030-01-01"}, {"status": "done"}),
    ("maintenance", {"title": "Tap"}, {"status": "resolved", "cost": "45.50"}),
    ("inventory", {"name": "Soap", "quantity": 3}, {"quantity": 9}),
    ("finances", {"kind": "expense", "category": "cleaning", "amount": "60", "occurred_on": "2030-01-01"}, {"amount": "70.00"}),
    ("reviews", {"guest_name": "Maya", "rating": 5, "reviewed_on": "2030-01-01"}, {"response": "Thanks"}),
])  # fmt: skip
def test_records_can_be_created_changed_and_deleted(client, home, path, data, change):
    created = client.post(f"/api/{path}", json=data | {"property_id": home.id})
    assert created.status_code == 201, created.text
    url = f"/api/{path}/{created.json()['id']}"
    updated = client.patch(url, json=change).json()
    assert all(updated[name] == value for name, value in change.items())
    assert client.patch(url, json={"unknown": 1}).status_code == 422
    assert client.patch(url, json={"property_id": 99}).status_code == 422
    assert client.delete(url).status_code == 204
    assert client.get(f"/api/{path}?property_id={home.id}").json() == []


def test_property_changes_are_validated(client, home):
    url = f"/api/properties/{home.id}"
    assert client.patch(url, json={"base_nightly_price": "500"}).status_code == 422
    assert client.patch(url, json={"timezone": "Mars/Base"}).status_code == 422
    assert client.patch(url, json={"check_in_time": "16:00"}).json()["check_in_time"] == "16:00:00"


def test_review_draft(client, home):
    review = client.post("/api/reviews", json={"property_id": home.id, "guest_name": "Maya Example", "rating": 5, "reviewed_on": "2030-01-01"}).json()
    draft = client.post(f"/api/reviews/{review['id']}/draft").json()
    assert draft["response_status"] == "draft" and "Maya" in draft["response"]


def test_demo_property_and_dashboard(client, session):
    assert seed.seed(session) is True
    assert seed.seed(session) is False
    property_id = session.query(Property).one().id
    assert session.query(Room).filter_by(room_type="bedroom").count() == 3
    overview = client.get(f"/api/overview?property_id={property_id}").json()
    assert overview["stays"][0]["checked_in"] is True
    assert overview["attention"]["low_stock"] == 2
    answer = client.post("/api/assistant", json={"property_id": property_id, "body": "What is our occupancy this month?"})
    assert answer.json()["agent"] == "revenue_analysis" and "%" in answer.json()["reply"]
