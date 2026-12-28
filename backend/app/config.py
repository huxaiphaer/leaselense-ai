"""Application settings. Everything is configurable through environment variables."""

from decimal import Decimal
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "LeaseLens AI"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://leaselens:leaselens@localhost:55432/leaselens"
    storage_dir: str = "./storage"
    max_upload_mb: int = 15
    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    # Tenant isolation: a request is tied to a tenant by its session cookie (web app) or X-API-Key
    # (scripts). The demo tenant and its user are seeded on start; change both secrets when public.
    demo_tenant_name: str = "Berlin Coffee GmbH (demo)"
    demo_tenant_api_key: str = "demo-berlin-coffee-key"
    demo_user_email: str = "demo@leaselens.local"
    demo_user_name: str = "Demo User"
    demo_user_password: str = "leaselens-demo"  # noqa: S105 - local default, overridden when deployed
    session_hours: int = 72
    cookie_secure: bool = False  # set to true behind HTTPS

    # LLM (OpenAI API or any OpenAI-compatible endpoint, e.g. OpenRouter)
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    llm_model: str = "gpt-4.1-mini"
    llm_temperature: float = 0.0
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2  # bounded retries per LLM node
    llm_input_cost_per_mtok: Decimal = Decimal("0.40")
    llm_output_cost_per_mtok: Decimal = Decimal("1.60")
    # hard daily spend cap across all tenants; above it the app runs deterministic only
    llm_daily_budget_usd: Decimal = Decimal("1.00")
    # "auto": use the LLM when a key is set, else deterministic extractors only
    llm_mode: str = Field(default="auto", pattern="^(auto|off|on)$")

    embedding_provider: str = Field(default="auto", pattern="^(auto|openai|hash)$")
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    # Guardrails
    min_retrieval_score: float = 0.25
    review_confidence_threshold: float = 0.75
    max_extraction_attempts: int = 2

    # Observability (LangSmith reads its own LANGSMITH_* env vars)
    langsmith_tracing: bool = False

    @property
    def llm_enabled(self) -> bool:
        if self.llm_mode == "off":
            return False
        return bool(self.openai_api_key)

    @property
    def use_remote_embeddings(self) -> bool:
        if self.embedding_provider == "hash":
            return False
        return bool(self.openai_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
