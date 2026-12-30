"""Encryption at rest for access codes, Wi-Fi passwords, identity documents and private links."""

from cryptography.fernet import Fernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import get_settings


class EncryptedText(TypeDecorator):
    """Text column that is encrypted before it reaches the database."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if not value:
            return None
        return Fernet(get_settings().encryption_key).encrypt(value.encode()).decode()

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return Fernet(get_settings().encryption_key).decrypt(value.encode()).decode()
