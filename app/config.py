from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    groq_api_key:str=""
    request_timeout: float = 30
    database_url: str = ""
    redis_url: str = ""
    rate_limit_per_minute: int = 60
    default_monthly_budget_usd: float = 5.0
    cache_ttl_seconds: int = 300
    otlp_endpoint: str = ""
