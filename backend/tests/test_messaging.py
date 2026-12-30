import hashlib
import hmac
import json
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.agents.runner import process_inbound
from app.config import get_settings
from app.integrations import email, google_calendar, whatsapp
from app.models import Conversation, Message
from app.services import messaging
from app.services.automation import create_due_messages
from app.services.messaging import add_message, deliver_queued


def webhook(client, text="What is the door code?", sender="15550100001", identifier="wamid.1", secret="test-app-secret"):
    value = {"contacts": [{"wa_id": sender, "profile": {"name": "Maya"}}],
             "messages": [{"id": identifier, "from": sender, "type": "text", "text": {"body": text}}]}  # fmt: skip
    body = json.dumps({"entry": [{"changes": [{"value": value}]}]}).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/api/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": signature})


def test_webhook_checks_signature_and_token(anonymous, session, home):
    assert webhook(anonymous, secret="wrong").status_code == 403
    assert session.query(Message).count() == 0
    query = "/api/webhooks/whatsapp?hub.verify_token={}&hub.challenge=42"
    assert anonymous.get(query.format("test-verify-token")).text == "42"
    assert anonymous.get(query.format("wrong")).status_code == 403


def test_whatsapp_message_is_answered_once_and_code_is_filled_at_delivery(anonymous, session, home, stay, monkeypatch):
    sent = []
    monkeypatch.setattr(whatsapp, "send_text", lambda to, text, in_reply_window: sent.append((to, text, in_reply_window)) or "wamid.out")
    home.auto_send_enabled = True
    session.commit()
    webhook(anonymous)
    webhook(anonymous)
    assert session.query(Conversation).one().guest_verified is True
    assert process_inbound(session) == 1
    assert process_inbound(session) == 0
    assert deliver_queued(session) == 1
    assert deliver_queued(session) == 0
    assert len(sent) == 1 and "9471" in sent[0][1] and sent[0][2] is True
    session.expire_all()
    stored = session.query(Message).filter_by(direction="outbound").one()
    assert stored.status == "sent" and "9471" not in stored.body


def test_unknown_number_is_not_verified(anonymous, session, home, stay):
    webhook(anonymous, sender="15559999999")
    assert session.query(Conversation).one().guest_verified is False


def test_delivery_failure_is_recorded_and_not_repeated(session, verified, monkeypatch):
    calls = []

    def fail(*_args, **_options):
        calls.append(1)
        raise httpx.ConnectError("secret detail")

    monkeypatch.setattr(whatsapp, "send_text", fail)
    verified.channel, verified.contact_address = "whatsapp", "15550100001"
    message = add_message(session, verified, direction="outbound", status="queued", body="Hello")
    session.commit()
    deliver_queued(session)
    deliver_queued(session)
    session.refresh(message)
    assert (message.status, message.error, len(calls)) == ("failed", "ConnectError", 1)


def test_queued_code_is_withheld_if_access_ends_before_delivery(session, verified, stay):
    verified.channel, verified.contact_address = "whatsapp", "15550100001"
    message = add_message(session, verified, direction="outbound", status="queued", body="{{access_code}}")
    stay.status = "cancelled"
    session.commit()
    deliver_queued(session)
    session.refresh(message)
    assert message.status == "failed" and "withheld" in message.error


def test_whatsapp_window_rules(monkeypatch):
    settings = get_settings()
    requests = []

    def post(url, **options):
        requests.append(options["json"])
        return httpx.Response(200, json={"messages": [{"id": "wamid.9"}]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(whatsapp.httpx, "post", post)
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "1")
    monkeypatch.setattr(settings, "whatsapp_access_token", "token")
    assert whatsapp.send_text("1555", "Hi", in_reply_window=True) == "wamid.9"
    with pytest.raises(Exception, match="24 hours"):
        whatsapp.send_text("1555", "Hi", in_reply_window=False)
    monkeypatch.setattr(settings, "whatsapp_template_name", "stay_update")
    whatsapp.send_text("1555", "Line one\n\nLine two", in_reply_window=False)
    assert requests[0]["type"] == "text"
    assert requests[1]["template"]["components"][0]["parameters"][0]["text"] == "Line one Line two"


def test_email_uses_encryption(monkeypatch):
    log = []

    class Server:
        def __init__(self, *_args, **_options): ...
        def __enter__(self): return self
        def __exit__(self, *_args): ...
        def starttls(self, context): log.append("tls")
        def login(self, *_args): log.append("login")
        def send_message(self, message): log.append(message["To"])

    settings = get_settings()
    for name, value in {"smtp_host": "mail.example.com", "smtp_from": "a@example.com", "smtp_username": "a"}.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(email.smtplib, "SMTP", Server)
    email.send_email("guest@example.com", "Hello", "Body")
    assert log == ["tls", "login", "guest@example.com"]


def test_manual_channel_returns_text_to_copy(client, session, verified):
    draft = client.post(f"/api/conversations/{verified.id}/inbound", json={"body": "What is the door code?"}).json()
    assert draft["status"] == "draft" and "{{access_code}}" in draft["body"]
    result = client.post(f"/api/messages/{draft['id']}/send").json()
    assert "9471" in result["text_to_copy"] and "9471" not in result["message"]["body"]
    assert client.post(f"/api/messages/{draft['id']}/send").status_code == 409


def test_scheduled_messages_are_written_once(session, home, stay):
    stay.check_in, stay.check_out = datetime(2030, 5, 10).date(), datetime(2030, 5, 14).date()
    session.commit()

    def at(day, hour):
        return datetime.combine(datetime(2030, 5, day), time(hour), ZoneInfo("UTC"))

    assert create_due_messages(session, at(1, 12)) == 0
    assert create_due_messages(session, at(5, 12)) == 1
    assert create_due_messages(session, at(5, 13)) == 0
    assert create_due_messages(session, at(9, 14)) == 0
    assert create_due_messages(session, at(9, 16)) == 1
    assert create_due_messages(session, at(13, 12)) == 1
    bodies = [message.body for message in session.query(Message).order_by(Message.id)]
    assert "welcome" in bodies[0] and "{{access_code}}" in bodies[1] and "Checkout is tomorrow" in bodies[2]
    assert messaging.conversation_for_booking(session, stay).guest_verified


def test_google_calendar_push_and_removal(session, home, stay, monkeypatch):
    calls = []

    def handle(request):
        calls.append((request.method, request.content.decode()))
        return httpx.Response(404 if request.method == "PUT" else 200, json={})

    def run():
        return google_calendar.push_pending(session, httpx.Client(transport=httpx.MockTransport(handle)))

    monkeypatch.setattr(get_settings(), "google_service_account_base64", "set")
    monkeypatch.setattr(google_calendar, "_access_token", lambda _: "token")
    home.google_calendar_id = "calendar@example.com"
    session.commit()
    assert run() == 1 and run() == 0
    assert [method for method, _ in calls] == ["PUT", "POST"] and "Maya" not in calls[1][1]
    stay.status, stay.google_sync_pending = "cancelled", True
    session.commit()
    run()
    assert calls[-1][0] == "DELETE"
