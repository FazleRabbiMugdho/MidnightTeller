from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    admin_token: str | None = None
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    openai_api_key: str | None = None
    google_api_key: str | None = None
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    llm_model: str = "openrouter/openai/gpt-4.1"
    llm_fallback_model: str = "openrouter/openai/gpt-4.1-mini"
    llm_tertiary_model: str | None = "google/gemini-2.5-flash"
    compile_budget_s: float = 6.5
    llm_call_timeout_s: float = 4.0
    supabase_timeout_s: float = 0.3
    session_idle_evict_s: int = 7200
    log_level: str = "INFO"

    @property
    def supabase_enabled(self) -> bool:
        """Return True when both Supabase URL and service role key are configured."""
        return bool(self.supabase_url and self.supabase_service_role_key)


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
