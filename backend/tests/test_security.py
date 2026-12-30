from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.config import Settings, get_settings
from app.integrations.ical import validate_public_url
from app.main import app
from app.models import AuditLog, Message, Owner
from app.services.common import DomainError, utc_now
from app.services.guest_access import render_for_sending

PUBLIC_PATHS = {
    "/api/health", "/api/webhooks/whatsapp", "/api/calendar/{token}.ics", "/api/auth/login", "/api/auth/logout",
}  # fmt: skip


def test_every_private_endpoint_needs_a_session(anonymous):
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path in PUBLIC_PATHS:
            continue
        url = path
        for name in ("property_id", "record_id", "rule_id", "feed_id", "guest_id", "booking_id", "conversation_id",
                     "message_id", "request_id", "review_id"):  # fmt: skip
            url = url.replace(f"{{{name}}}", "1")
        for method in operations:
            assert anonymous.request(method, url, json={}).status_code == 401, f"{method} {path}"
            checked += 1
    assert checked > 50


def test_login_rejects_wrong_password_and_limits_attempts(anonymous):
    attempt = {"email": "owner@example.com", "password": "wrong"}
    codes = [anonymous.post("/api/auth/login", json=attempt).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_changes_need_the_dashboard_header(client):
    with TestClient(app, cookies=dict(client.cookies)) as other_site:
        assert other_site.get("/api/properties").status_code == 200
        assert other_site.post("/api/guests", json={"full_name": "A"}).status_code == 403


def test_only_one_owner_can_exist(client, session):
    session.add(Owner(id=2, email="second@example.com", password_hash="x"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_secrets_are_encrypted_and_not_listed(client, session, home):
    stored = session.execute(text("SELECT access_code, wifi_password FROM properties")).one()
    assert "9471" not in stored[0] and "wifi-secret-value" not in stored[1]
    listing = client.get("/api/properties").text
    assert "9471" not in listing and "wifi-secret-value" not in listing
    assert client.post(f"/api/properties/{home.id}/secrets/reveal").json()["access_code"] == "9471"
    assert session.query(AuditLog).filter_by(action="property.secrets_viewed").count() == 1


def test_identity_document_is_encrypted_and_audited(client, session):
    guest = client.post("/api/guests", json={"full_name": "Maya", "phone": "+1 555 010 0001"}).json()
    assert guest["phone"] == "15550100001"
    client.put(f"/api/guests/{guest['id']}/identity", json={"identity_document": "PASSPORT-77"})
    assert "PASSPORT-77" not in session.execute(text("SELECT identity_document FROM guests")).scalar()
    assert "PASSPORT-77" not in client.get("/api/guests").text
    assert client.post(f"/api/guests/{guest['id']}/identity/reveal").json()["identity_document"] == "PASSPORT-77"


def test_encryption_key_survives_lost_padding():
    key = get_settings().encryption_key
    assert key.endswith("=")
    assert Settings(encryption_key=key.rstrip("=")).encryption_key == key
    with pytest.raises(ValueError):
        Settings(encryption_key="too-short")


def _code_message(session, conversation) -> Message:
    message = Message(conversation_id=conversation.id, direction="outbound", status="draft", body="Code: {{access_code}}")
    session.add(message)
    session.commit()
    return message


def test_code_is_released_only_to_a_verified_guest_during_the_stay(session, verified, stay):
    message = _code_message(session, verified)
    assert render_for_sending(session, message) == "Code: 9471"
    assert message.body == "Code: {{access_code}}"
    for moment in (utc_now() - timedelta(days=5), utc_now() + timedelta(days=5)):
        with pytest.raises(DomainError):
            render_for_sending(session, message, moment)


@pytest.mark.parametrize("change", ["unverified", "cancelled", "checked_out", "unlinked"])
def test_code_is_withheld_when_any_condition_fails(session, verified, stay, change):
    message = _code_message(session, verified)
    if change == "unverified":
        verified.guest_verified = False
    elif change == "cancelled":
        stay.status = "cancelled"
    elif change == "checked_out":
        stay.checked_out_at = utc_now()
    else:
        verified.booking = None
    session.commit()
    with pytest.raises(DomainError) as error:
        render_for_sending(session, message)
    assert error.value.status == 403


def test_linking_another_booking_removes_verification(client, session, stranger, stay):
    url = f"/api/conversations/{stranger.id}"
    assert client.patch(url, json={"guest_verified": True}).json()["guest_verified"] is True
    assert client.patch(url, json={"booking_id": stay.id}).json()["guest_verified"] is False


@pytest.mark.parametrize("url", ["http://example.com/a.ics", "https://127.0.0.1/a.ics", "https://10.0.0.5/a.ics",
                                 "https://169.254.169.254/latest", "https://[::1]/a.ics", "file:///etc/passwd"])  # fmt: skip
def test_calendar_links_cannot_reach_internal_addresses(url):
    with pytest.raises(DomainError):
        validate_public_url(url)
