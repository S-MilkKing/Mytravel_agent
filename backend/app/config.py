"""发布版后端配置。"""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from . import __version__


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "MyAgent 智能旅行助手"
    app_version: str = __version__
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    amap_api_key: str = ""
    amap_request_budget: int = Field(default=100, ge=1)
    amap_qps: float = Field(default=3, gt=0, le=100)
    amap_detail_concurrency: int = Field(default=1, ge=1, le=8)
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model_id: str = "deepseek v4"
    unsplash_access_key: str = ""
    langfuse_enabled: bool = False
    langfuse_base_url: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_environment: str = "myagent-local"
    langfuse_release: str | None = None

    def get_cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()


def get_settings() -> Settings:
    return settings


def validate_config():
    if not settings.amap_api_key:
        raise ValueError("AMAP_API_KEY 未配置")
    if not settings.llm_api_key:
        print("⚠️ LLM_API_KEY 未配置，在线行程无法生成")


def print_config():
    print(f"应用名称: {settings.app_name}")
    print(f"版本: {settings.app_version}")
    print(f"服务器: {settings.host}:{settings.port}")
    print(f"高德地图API Key: {'已配置' if settings.amap_api_key else '未配置'}")
    print(f"LLM API Key: {'已配置' if settings.llm_api_key else '未配置'}")
    print(f"LLM Model: {settings.llm_model_id}")
    print(f"日志级别: {settings.log_level}")
