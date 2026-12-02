from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_API_KEY_LENGTH = 24


class Settings(BaseSettings):
    """Application settings, read from environment variables and an optional .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # General
    api_key: SecretStr
    log_level: str = "INFO"
    http_timeout_seconds: float = Field(default=10.0, gt=0)

    # Spotify
    spotify_client_id: str
    spotify_client_secret: SecretStr
    spotify_refresh_token: SecretStr | None = None
    spotify_token_file: Path = Path("data/spotify_token.json")
    spotify_device_wait_seconds: float = Field(default=30.0, ge=0, le=120)
    spotify_device_poll_interval: float = Field(default=1.5, gt=0, le=10)

    @field_validator("api_key")
    @classmethod
    def _api_key_long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < MIN_API_KEY_LENGTH:
            raise ValueError(f"API_KEY must be at least {MIN_API_KEY_LENGTH} characters")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
