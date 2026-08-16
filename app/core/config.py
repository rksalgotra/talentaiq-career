from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import Literal


class Settings(BaseSettings):
    app_name: str = "TalentAIQ Career"
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = False

    database_url: str
    sync_database_url: str
    db_pool_size: int = 10
    db_max_overflow: int = 20

    redis_url: str = "redis://localhost:6379/0"
    redis_dedup_ttl: int = 86400
    redis_session_ttl: int = 3600
    redis_rate_limit_window: int = 60

    supabase_jwt_secret: str
    internal_service_key: str
    supabase_url: str = ""
    next_public_supabase_url: str = ""
    next_public_supabase_anon_key: str = ""

    waba_verify_token: str
    waba_app_secret: str
    waba_phone_number_id: str = ""
    waba_api_version: str = "v20.0"

    anthropic_api_key: str
    sonnet_model: str = "claude-sonnet-4-6"
    haiku_model: str = "claude-haiku-4-5-20251001"

    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    s3_bucket: str = "talentaiq-career-dev"
    s3_region: str = "ap-south-1"

    oxylabs_username: str = ""
    oxylabs_password: str = ""
    webshare_username: str = ""
    webshare_password: str = ""
    apify_api_token: str = ""

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    pgadmin_email: str = "admin@talentaiq.in"
    pgadmin_password: str = ""
    posthog_api_key: str = ""
    sentry_dsn: str = ""

    pii_encryption_key: str
    data_retention_days: int = 90

    rate_limit_api_rpm: int = 100
    rate_limit_apply_per_hour: int = 10
    rate_limit_concurrent_sessions: int = 5

    match_score_threshold: float = 0.70
    max_daily_applications: int = 50
    postgres_password: str = ""

    class Config:
        env_file = ".env"
        case_sensitive = False
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
