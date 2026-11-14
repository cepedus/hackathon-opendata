from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSecrets(BaseSettings):
    """Settings for the application."""

    model_config = SettingsConfigDict(env_file="./conf/secrets.env", env_file_encoding="utf-8", extra="ignore")

    hemicycle_api_key: str
