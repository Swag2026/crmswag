from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/debt_crm"

    # Redis (rate limiting)
    redis_url: str = "redis://localhost:6379/0"

    # JWT
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14

    # Odoo source connection
    odoo_url: str = "https://db.swag.com.sa"
    odoo_db: str = "db2"
    odoo_login: str = ""
    odoo_api_key: str = ""

    # Sync
    sync_batch_size: int = 500
    sync_interval_minutes: int = 15

    # CORS
    cors_origins: str = "http://localhost:3000"

    # Email notifications (SMTP)
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_from: str = "no-reply@debt-crm.local"

    # Promise-to-pay follow-up
    promise_check_hour_utc: int = 6

    # Shared secret for /internal/cron/* endpoints (Vercel sends it as
    # "Authorization: Bearer <CRON_SECRET>" automatically when a project
    # env var named CRON_SECRET is set).
    cron_secret: str = "change-me-cron-secret"

    # AI features (Prompt 1)
    anthropic_api_key: str = ""

    # Notification channels (Prompt 3)
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""
    twilio_sms_from: str = ""
    telegram_bot_token: str = ""
    teams_webhook_url: str = ""
    slack_webhook_url: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
