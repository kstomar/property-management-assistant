import smtplib
import ssl
from email.message import EmailMessage

from app.config import get_settings
from app.services.common import DomainError


def send_email(recipient: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.email_configured:
        raise DomainError("Email is not configured")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.smtp_from, recipient, subject
    message.set_content(body)
    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        connection = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20, context=context)
    else:
        connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
    with connection as client:
        if settings.smtp_port != 465:
            client.starttls(context=context)
        if settings.smtp_username:
            client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(message)
