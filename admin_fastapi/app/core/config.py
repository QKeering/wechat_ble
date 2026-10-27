from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "QKeer Admin FastAPI"
    env: str = "development"
    database_url: str = "sqlite:///./qkeer_admin.db"
    redis_url: str = "redis://127.0.0.1:6379/0"
    other_api_base_url: str = ""
    wx_miniapp_appid: str = ""
    wx_miniapp_secret: str = ""
    sms_provider: str = ""
    sms_api_url: str = ""
    sms_api_token: str = ""
    sms_sign_name: str = ""
    sms_template_code: str = ""
    sms_timeout_seconds: int = 10
    tencent_sms_secret_id: str = ""
    tencent_sms_secret_key: str = ""
    tencent_sms_sdk_app_id: str = ""
    tencent_sms_region: str = "ap-guangzhou"
    tencent_sms_endpoint: str = "sms.tencentcloudapi.com"
    tencent_sms_nation_code: str = "+86"
    tencent_sms_template_params: str = "code"
    tencent_sms_code_expire_minutes: int = 5

    growth_ai_provider: str = "qwen"
    dashscope_api_key: str = ""
    dashscope_chat_model: str = "qwen3.7-plus"
    dashscope_compatible_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    volcengine_ark_api_key: str = ""
    volcengine_ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    doubao_chat_model: str = ""
    ali_asr_api_key: str = ""
    ali_asr_model: str = "qwen3-asr-flash"
    ali_asr_endpoint: str = "https://dashscope.aliyuncs.com/api/v1/services/audio/asr/transcription"
    ali_tts_api_key: str = ""
    ali_tts_model: str = "cosyvoice-v3.5-flash"
    ali_tts_voice: str = "longxiaochun"
    ali_tts_fallback_model: str = "qwen-tts"
    ali_tts_fallback_voice: str = "Cherry"
    ali_tts_endpoint: str = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2audio/speech-synthesis"
    app_public_base_url: str = ""
    sleepfm_service_token: str = ""
    sleepfm_hash_secret: str = ""
    sleepfm_consented_user_ids: str = ""
    ringfm_base_url: str = "https://www.qkeering.com"
    ringfm_bridge_secret: str = ""
    ringfm_timeout_seconds: int = 12
    ringfm_bridge_debug: bool = False

    # Metabolic business rollout and server-only service settings.
    metabolic_enabled_user_ids: str = ""
    metabolic_synthetic_user_ids: str = ""
    metabolic_timeout_seconds: int = 60
    metabolic_real_pdf_enabled: bool = False
    metabolic_base_url: str = "https://www.qkeering.com/research"
    metabolic_basic_username: str = ""
    metabolic_basic_password: str = ""
    metabolic_user_hash_secret: str = ""

    token_header: str = "Authorization"
    token_prefix: str = "Bearer "
    token_secret: str = "change-me"
    admin_token_expire_minutes: int = 30
    app_token_expire_minutes: int = 43200

    cors_origins: str = Field(default="*")
    upload_dir: str = "upload"

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def upload_path(self) -> Path:
        return Path(self.upload_dir).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
