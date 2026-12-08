import logging
import re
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
    sleep_score_independent_metrics_enabled: bool = False  # legacy flag; no longer sends unapproved hrvRecords
    sleep_score_base_url: str = "https://www.qkeering.com/api"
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
    # App store review login (Google Play / App Store). Fails closed unless all
    # three values are configured; the fixed code only works for this phone.
    app_review_login_enabled: bool = False
    app_review_login_phone: str = ""
    app_review_login_code: str = ""
    # Public legal pages (e.g. /app/account-deletion). Operations fills these in.
    app_public_operator_name: str = ""
    app_public_contact_email: str = ""

    growth_ai_provider: str = "qwen"
    dashscope_api_key: str = ""
    dashscope_chat_model: str = "qwen3.7-plus"
    dashscope_compatible_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ring_size_vision_api_key: str = ""
    ring_size_vision_model: str = "qwen3-vl-plus"
    ring_size_vision_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ring_size_vision_timeout_seconds: int = 90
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
    # Partner OpenAPI is disabled until the two independent HMAC secrets are
    # configured.  Do not reuse the App login secret for this surface.
    openapi_token_hash_secret: str = ""
    openapi_cursor_secret: str = ""
    openapi_token_ttl_seconds: int = 900
    openapi_max_data_window_days: int = 31
    openapi_ringfm_rate_per_minute: int = 6
    openapi_ringfm_max_concurrent: int = 1
    # Temporary partner integration guard: public routes are fixed to this
    # external/internal user pair and never accept a caller-selected user ID.
    openapi_fixed_external_user_id: str = "231"
    openapi_fixed_internal_user_id: int = 231
    # JSON array or comma-separated dot paths approved by RingFM maintenance.
    # An empty value fails closed and exposes no upstream response fields.
    openapi_ringfm_allowed_fields: str = ""
    bioage_base_url: str = "https://www.qkeering.com/research"
    bioage_basic_username: str = ""
    bioage_basic_password: str = ""
    bioage_user_hash_secret: str = ""
    bioage_timeout_seconds: int = 20
    # Explicit business rollout; independent of research model publication.
    metabolic_enabled_user_ids: str = "*"
    metabolic_synthetic_user_ids: str = ""
    metabolic_timeout_seconds: int = 60
    metabolic_real_pdf_enabled: bool = False
    metabolic_base_url: str = "https://www.qkeering.com/research"
    metabolic_basic_username: str = ""
    metabolic_basic_password: str = ""
    metabolic_user_hash_secret: str = ""
    bioage_synthetic_test_user_ids: str = ""

    tiansui_identity_token_sha256: str = ""
    tiansui_identity_scope: str = ""
    tiansui_activities_enabled: bool = False
    tiansui_report_ocr_enabled: bool = False
    tiansui_report_ocr_endpoint: str = ""
    tiansui_report_ocr_token: str = ""
    partner_identity_hash_secret: str = ""

    token_header: str = "Authorization"
    # Public enterprise/customer-service identifiers; not a personal WeChat account.
    xiaoqing_wechat_corp_id: str = ""
    xiaoqing_wechat_kf_url: str = ""
    token_prefix: str = "Bearer "
    token_secret: str = "change-me"
    admin_token_expire_minutes: int = 30
    app_token_expire_minutes: int = 43200

    cors_origins: str = Field(default="*")
    upload_dir: str = "upload"

    def model_post_init(self, __context) -> None:
        # The app login page enforces these formats before calling the API, so a
        # misconfigured review account would silently block reviewers.
        if not self.app_review_login_enabled:
            return
        logger = logging.getLogger(__name__)
        if not re.fullmatch(r"1[3-9][0-9]{9}", self.app_review_login_phone.strip()):
            logger.error("APP_REVIEW_LOGIN_PHONE must be a mainland 11-digit mobile number")
        if not re.fullmatch(r"[0-9]{6}", self.app_review_login_code.strip()):
            logger.error("APP_REVIEW_LOGIN_CODE must be exactly 6 ASCII digits")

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
