from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = (
        "postgresql+psycopg://opticam:opticam@localhost:5432/opticam"
    )
    test_database_url: str = (
        "postgresql+psycopg://opticam:opticam@localhost:5432/opticam_test"
    )
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "opticam123"
    jwt_secret: str = "change-me"
    jwt_expire_hours: int = 8
    env: str = "dev"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings (plan section 8.1)."""
    return Settings()


#: Convenience alias for modules that import the settings directly.
settings = get_settings()
