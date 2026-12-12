from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Clinical Trial Intelligence"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    database_url: str = (
        "postgresql+psycopg://cti_app:cti_local_dev_password_change_me@postgres:5432/clinical_trials"
    )

    # Embeddings & Reranking
    embedding_provider: str = "medcpt"  # medcpt | deterministic_test
    medcpt_query_model: str = "ncbi/MedCPT-Query-Encoder"
    medcpt_article_model: str = "ncbi/MedCPT-Article-Encoder"
    embedding_dimension: int = 768
    cross_encoder_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    require_embedding_service: bool = True

    # Retrieval hyperparameters
    bm25_candidate_k: int = 30
    dense_candidate_k: int = 30
    rrf_k: int = 60
    rerank_top_k: int = 12

    # Optional Azure OpenAI
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_api_version: str = "2024-08-01-preview"
    azure_openai_deployment_name: str = ""

    # Auth & RBAC
    auth_mode: str = "local_jwt"  # local_jwt | entra_id
    jwt_secret_key: str = "replace-with-32-plus-byte-local-dev-secret-never-use-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120
    entra_tenant_id: str = ""
    entra_client_id: str = ""
    entra_issuer: str = ""
    entra_jwks_uri: str = ""

    # Security & Rate Limiting
    rate_limit_requests_per_minute: int = 120
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # OpenTelemetry
    otel_service_name: str = "clinical-trial-intelligence-api"
    otel_exporter_otlp_endpoint: str = ""
    otel_enable_console_export: bool = False

    # Runtime fault injection switches (for explicit testing/incident reproduction only)
    simulate_embedding_failure: bool = False
    simulate_audit_db_failure: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def azure_openai_configured(self) -> bool:
        return bool(
            self.azure_openai_endpoint.strip()
            and self.azure_openai_api_key.strip()
            and self.azure_openai_deployment_name.strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
