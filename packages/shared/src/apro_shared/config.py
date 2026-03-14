from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from apro_shared.aws import resolve_secret_value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: str = "dev"
    aws_region: str = "us-east-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    aws_session_token: str | None = None
    aws_profile: str | None = None
    aws_secrets_manager_prefix: str | None = None

    postgres_dsn: str = "sqlite+pysqlite:///./data/apro.db"
    redis_url: str = "redis://localhost:6379/0"
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_group_id: str = "apro-risk-orchestrator"
    kafka_portfolio_topic: str = "portfolio.ingested"
    kafka_risk_run_topic: str = "risk.run.requested"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    qdrant_collection_name: str = "policy_documents"
    qdrant_local_path: str = "./data/qdrant"

    openrouter_api_key: str | None = None
    openrouter_api_key_secret_id: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    router_model: str = "openai/gpt-4.1-mini"
    synthesis_model: str = "openai/gpt-4.1"
    critic_model: str = "openai/gpt-4.1-mini"
    fallback_model: str = "anthropic/claude-3.5-haiku"

    enable_grounded_only: bool = True
    result_cache_ttl_seconds: int = 300
    embed_cache_ttl_seconds: int = 86400
    simulation_default_paths: int = 10000
    max_allowed_output_tokens: int = 1200
    llm_timeout_seconds: int = 30
    llm_max_retries: int = 2
    cloudwatch_namespace: str = "RiskOrchestrator"
    auth_enabled: bool = True
    auth_tokens_json: str = (
        '[{"token":"dev-risk-analyst-token","user_id":"analyst-dev","role":"risk_analyst",'
        '"portfolios":["*"]},{"token":"dev-platform-token","user_id":"platform-dev",'
        '"role":"platform_engineer","portfolios":["*"]}]'
    )
    enable_scheduler: bool = True
    scheduler_poll_seconds: int = 5

    seed_demo_data: bool = True
    default_portfolio_id: str = "PORT-123"
    next_public_api_base_url: str = "http://localhost:8000"
    llm_enabled: bool = Field(default=False, alias="LLM_ENABLED")

    def model_post_init(self, __context: object) -> None:
        self.openrouter_api_key = resolve_secret_value(
            secret_value=self.openrouter_api_key,
            secret_id=self.openrouter_api_key_secret_id,
            region_name=self.aws_region,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
