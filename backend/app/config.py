from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração via ambiente. Segredos não têm valor padrão: sem eles a API não sobe."""

    # hide_input_in_errors: um erro de validação não pode imprimir o segredo no log.
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    # Obrigatórios
    jwt_secret: str = Field(min_length=32)
    database_url: str = Field(min_length=1)
    admin_email: str = Field(min_length=3)
    admin_password: str = Field(min_length=12)

    # Opcionais
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # Usado quando o principal está sobrecarregado ou demora demais.
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = 15
    session_minutes: int = 120
    cookie_secure: bool = True
    data_path: str = "/app/data"
    static_path: str = "/app/static"

    # Limites
    query_timeout_seconds: float = 10
    query_max_rows: int = 1000
    query_max_result_bytes: int = 5 * 1024 * 1024
    # Quanto a memória pode crescer após a carga (~135 MB). Cabe nos 512 MB da instância:
    # a consulta falha antes de o servidor ser derrubado.
    memory_growth_mb: int = 280
    worker_threads: int = 10
    max_body_bytes: int = 5 * 1024 * 1024

    @field_validator("admin_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


@lru_cache
def get_settings() -> Settings:
    return Settings()
