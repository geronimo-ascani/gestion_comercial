import base64
import binascii
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    jwt_secret_key: SecretStr
    jwt_access_token_minutes: int = Field(default=60, gt=0, le=1440)
    password_reset_token_minutes: int = Field(default=30, gt=0, le=1440)
    frontend_base_url: str = "http://localhost:5173"
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_sender: str | None = None
    smtp_starttls: bool = True
    smtp_use_ssl: bool = False
    # Alternativa HTTPS al SMTP (Render Free bloquea los puertos SMTP).
    brevo_api_key: SecretStr | None = None
    email_worker_interval_seconds: float = Field(default=5, gt=0, le=300)
    email_worker_max_intentos: int = Field(default=3, gt=0, le=10)
    email_worker_retry_minutes: float = Field(default=5, gt=0, le=1440)
    email_worker_stale_minutes: float = Field(default=10, gt=0, le=1440)
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # MercadoPago: las credenciales de la app son globales; los tokens OAuth
    # de cada vendedor se cifran y se guardan por empresa en la base de datos.
    mp_env: Literal["test", "production"] = "test"
    mp_client_id: str | None = None
    mp_client_secret: SecretStr | None = None
    mp_webhook_secret: SecretStr | None = None
    mp_token_encryption_key: SecretStr | None = None
    mp_redirect_uri: str | None = None
    mp_notification_url: str | None = None
    mp_back_url: str = "http://localhost:5173/payments"
    mp_site_id: str = "MLA"
    mp_moneda: str = "ARS"
    mp_reconciliar_dias: int = Field(default=7, ge=1, le=90)
    mp_worker_interval_seconds: float = Field(default=30, gt=0, le=300)
    mp_reintento_minutos: float = Field(default=5, gt=0, le=1440)
    mp_notificacion_stale_minutes: float = Field(default=10, gt=0, le=1440)
    mp_notificacion_reintento_minutos: float = Field(
        default=1, gt=0, le=1440
    )
    mp_notificacion_max_intentos: int = Field(default=5, gt=0, le=20)

    @field_validator(
        "mp_client_secret", "mp_webhook_secret", "mp_token_encryption_key",
        mode="before",
    )
    @classmethod
    def secreto_mp_vacio_a_none(cls, valor: object) -> object:
        return valor if valor else None

    @field_validator("brevo_api_key", mode="before")
    @classmethod
    def brevo_api_key_vacia_a_none(cls, valor: object) -> object:
        return valor if valor else None

    @field_validator("mp_token_encryption_key")
    @classmethod
    def validar_clave_cifrado_mp(cls, valor: SecretStr | None) -> SecretStr | None:
        if valor is None:
            return valor
        try:
            clave = base64.b64decode(valor.get_secret_value(), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(
                "MP_TOKEN_ENCRYPTION_KEY debe estar en base64 válido"
            ) from exc
        if len(clave) != 32:
            raise ValueError(
                "MP_TOKEN_ENCRYPTION_KEY debe decodificar 32 bytes (AES-256)"
            )
        return valor

    @field_validator("jwt_secret_key")
    @classmethod
    def validar_jwt_secret_key(cls, valor: SecretStr) -> SecretStr:
        if len(valor.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY debe tener al menos 32 caracteres")
        return valor

    @field_validator("database_url")
    @classmethod
    def normalizar_database_url(cls, valor: str) -> str:
        return valor.replace("postgresql+psycopg://", "postgresql://", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
