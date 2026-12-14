"""Application settings loaded from environment variables (prefix TRADENEXUS_)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-insecure-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="TRADENEXUS_",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "TradeNexus"
    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./tradenexus.db"
    jwt_secret: str = DEV_SECRET
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = Field(default=60, ge=1, le=10080)

    page_size_default: int = Field(default=25, ge=1, le=500)
    page_size_max: int = Field(default=200, ge=1, le=1000)

    rate_limit_capacity: int = Field(default=120, ge=1)
    rate_limit_refill_per_second: float = Field(default=30.0, gt=0)
    rate_limit_enabled: bool = True

    log_level: str = "INFO"

    @model_validator(mode="after")
    def _production_secret(self) -> Settings:
        if self.environment == "production" and self.jwt_secret == DEV_SECRET:
            raise ValueError("TRADENEXUS_JWT_SECRET must be set in production")
        if self.page_size_default > self.page_size_max:
            raise ValueError("page_size_default cannot exceed page_size_max")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
