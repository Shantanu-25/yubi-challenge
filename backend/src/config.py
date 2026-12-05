"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for APMS backend."""

    app_name: str = "APMS"
    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    database_url: str = "sqlite:///./apms_local.db"

    default_simulation_seed: int = 42
    default_simulation_days: int = 504
    default_num_clients: int = 50
    risk_free_rate: float = 0.04
    llm_mode: str = "deterministic"

    api_key_required: bool = False
    apms_api_key: str = "dev-apms-local-key"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
