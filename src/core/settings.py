from __future__ import annotations

from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Application ───────────────────────────────────────────────────────────
    app_name: str = "AIStockResearch"
    app_env: str = "development"   # development | staging | production
    debug: bool = True
    secret_key: str = "change-me-in-production"

    # ── PostgreSQL ────────────────────────────────────────────────────────────
    database_url: str = "postgresql+psycopg2://postgres:password@localhost:5432/aistockresearch"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # ── OIDC login and first-party analytics ──────────────────────────────────
    auth_oidc_discovery_url: str = ""
    auth_oidc_client_id: str = ""
    auth_oidc_client_secret: str = ""
    auth_oidc_redirect_uri: str = ""
    auth_admin_emails: str = ""
    auth_frontend_url: str = "http://127.0.0.1:3000"
    analytics_retention_days: int = 90

    # ── Razorpay billing ─────────────────────────────────────────────────────
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    razorpay_currency: str = "INR"
    razorpay_edge_monthly_plan_id: str = ""
    razorpay_edge_annual_plan_id: str = ""
    razorpay_intelligence_monthly_plan_id: str = ""
    razorpay_intelligence_annual_plan_id: str = ""
    razorpay_edge_one_time_amount_paise: int | None = Field(default=None, gt=0)
    razorpay_intelligence_one_time_amount_paise: int | None = Field(default=None, gt=0)

    # ── Redis ─────────────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ── LLM provider (watsonx | deepseek | openai | ollama) ──────────────────
    llm_provider: str = "watsonx"

    # IBM Cloud Pak for Data (CPD / watsonx)
    watsonx_url:        str = ""
    watsonx_project_id: str = ""
    watsonx_model:      str = Field(
        default="openai/gpt-oss-120b",
        validation_alias=AliasChoices("WATSONX_MODEL_ID", "WATSONX_MODEL"),
    )
    watsonx_api_version: str = "2023-05-29"
    watsonx_version:    str = "2023-05-29"
    watsonx_username:   str = ""   # SSO username
    watsonx_api_key:    str = ""   # CPD API key (exchanged for Bearer token)
    watsonx_token:      str = ""   # optional: direct Bearer token (overrides api_key)
    llm_input_cost_per_1m_usd: float | None = Field(default=None, ge=0)
    llm_output_cost_per_1m_usd: float | None = Field(default=None, ge=0)

    # DeepSeek
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_max_tokens: int = 4096
    embedding_model: str = "text-embedding-3-small"

    # Ollama (local)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "deepseek-r1:7b"

    # ── Data paths (resolved relative to project root) ────────────────────────
    raw_data_dir: Path = _PROJECT_ROOT / "data" / "raw"
    processed_data_dir: Path = _PROJECT_ROOT / "data" / "processed"
    reports_dir: Path = _PROJECT_ROOT / "data" / "reports"
    chroma_persist_dir: Path = _PROJECT_ROOT / "data" / "chroma"
    duckdb_path: Path = _PROJECT_ROOT / "database" / "duckdb" / "quant.db"
    audit_duckdb_path: Path = _PROJECT_ROOT / "database" / "duckdb" / "audit.duckdb"
    market_ingestion_ledger_path: Path = _PROJECT_ROOT / "data" / "cache" / "market_ingestion.sqlite3"
    stock_universe_cache_path: Path = _PROJECT_ROOT / "data" / "cache" / "stock_universe.json"
    knowledge_dir: Path = _PROJECT_ROOT / "knowledge"
    log_dir: Path = _PROJECT_ROOT / "logs"

    # ── NSE / Market ──────────────────────────────────────────────────────────
    ohlcv_start_date: str = "2015-01-01"
    default_interval: str = "1d"

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = "INFO"
    json_logs: bool = False   # True in production / Docker

    # ── API ───────────────────────────────────────────────────────────────────
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_workers: int = 4

    # ── Dashboard ─────────────────────────────────────────────────────────────
    dashboard_port: int = 8501

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, v: str) -> str:
        return v.upper()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def project_root(self) -> Path:
        return _PROJECT_ROOT


# Singleton — import this everywhere
settings = Settings()
