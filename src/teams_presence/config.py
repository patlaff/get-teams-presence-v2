from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    client_id: str
    tenant_id: str = "common"
    poll_interval_seconds: int = 30
    port: int = 8080
    token_cache_path: str = "~/.teams_presence_token_cache"
