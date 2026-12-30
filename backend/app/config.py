from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    redis_url: str = "redis://redis:6379/0"
    session_secret: str
    encryption_key: str
    owner_email: str
    owner_password: str
    session_hours: int = 12
    cookie_secure: bool = False
    public_url: str = "http://localhost:3000"
    seed_demo_data: bool = False

    llm_provider: str = "anthropic"
    llm_model: str = "claude-sonnet-5-6"
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_api_version: str = "v23.0"
    whatsapp_template_name: str = ""
    whatsapp_template_language: str = "en"

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    google_service_account_base64: str = ""

    calendar_sync_minutes: int = 30
    calendar_stale_hours: int = 6

    @field_validator("encryption_key")
    @classmethod
    def check_encryption_key(cls, value: str) -> str:
        """Restore the "=" padding, which some Docker Compose versions strip, and reject a bad key at startup."""
        padded = value.rstrip("=") + "=" * (-len(value.rstrip("=")) % 4)
        Fernet(padded)
        return padded

    @property
    def whatsapp_configured(self) -> bool:
        return bool(self.whatsapp_phone_number_id and self.whatsapp_access_token)

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def llm_configured(self) -> bool:
        keys = {"anthropic": self.anthropic_api_key, "openai": self.openai_api_key}
        return bool(keys.get(self.llm_provider))


@lru_cache
def get_settings() -> Settings:
    return Settings()
