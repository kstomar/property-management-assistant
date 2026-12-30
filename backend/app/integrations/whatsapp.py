"""WhatsApp Business Cloud API."""

import hashlib
import hmac
import re
from dataclasses import dataclass

import httpx

from app.config import get_settings
from app.services.common import DomainError


@dataclass(frozen=True)
class IncomingMessage:
    external_id: str
    sender: str
    name: str
    text: str


def signature_is_valid(body: bytes, header: str | None) -> bool:
    secret = get_settings().whatsapp_app_secret
    if not secret or not header:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)


def parse_webhook(payload: dict) -> list[IncomingMessage]:
    messages = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {
                contact.get("wa_id"): (contact.get("profile") or {}).get("name")
                for contact in value.get("contacts", [])
            }
            for message in value.get("messages", []):
                is_text = message.get("type") == "text"
                messages.append(
                    IncomingMessage(
                        external_id=message["id"],
                        sender=message["from"],
                        name=((names.get(message["from"]) or "").strip() or "Guest")[:200],
                        text=message["text"]["body"] if is_text else f"[{message.get('type', 'unknown')} message]",
                    )
                )
    return messages


def send_text(recipient: str, text: str, *, in_reply_window: bool) -> str:
    settings = get_settings()
    if not settings.whatsapp_configured:
        raise DomainError("WhatsApp is not configured")
    payload: dict = {"messaging_product": "whatsapp", "to": recipient}
    if in_reply_window:
        payload |= {"type": "text", "text": {"body": text, "preview_url": False}}
    elif settings.whatsapp_template_name:
        parameter = {"type": "text", "text": re.sub(r"\s+", " ", text)}
        payload |= {
            "type": "template",
            "template": {
                "name": settings.whatsapp_template_name,
                "language": {"code": settings.whatsapp_template_language},
                "components": [{"type": "body", "parameters": [parameter]}],
            },
        }
    else:
        raise DomainError("The guest last wrote over 24 hours ago, so WhatsApp needs an approved template")
    response = httpx.post(
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/{settings.whatsapp_phone_number_id}/messages",
        headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
        json=payload,
        timeout=20,
    )
    if response.is_error:
        raise DomainError(f"WhatsApp refused the message (status {response.status_code})")
    return response.json()["messages"][0]["id"]
