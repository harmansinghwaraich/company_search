from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings
from typing import Optional


class AppSettings(BaseSettings):
    app_name: str = Field(default="company-search-api", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8080, alias="APP_PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    es_host: str = Field(default="https://localhost:9200", alias="ES_HOST")
    es_username: Optional[str] = Field(default=None, alias="ES_USERNAME")
    es_password: Optional[str] = Field(default=None, alias="ES_PASSWORD")
    es_verify_ssl: bool = Field(default=False, alias="ES_VERIFY_SSL")

    es_max_connections: int = Field(default=100, alias="ES_MAX_CONNECTIONS")
    es_request_timeout_sec: int = Field(default=8, alias="ES_REQUEST_TIMEOUT_SEC")
    
    # NEW: Intelligent search index with synonym support
    es_intelligent_index: str = Field(default="company_intelligent", alias="ES_INTELLIGENT_INDEX")

    es_vector_index: str = Field(default="company_vector", alias="ES_VECTOR_INDEX")
    openai_api_key: Optional[str] = Field(default=None, alias="OPENAI_API_KEY")
    es_tags_vector_index: str = Field(default="company_tags_vector", alias="ES_TAGS_VECTOR_INDEX")
    es_tags_intelligent_index: str = Field(default="company_tags_intelligent", alias="ES_TAGS_INTELLIGENT_INDEX")

    class Config:
        env_file = None
        extra = "ignore"


settings = AppSettings()

