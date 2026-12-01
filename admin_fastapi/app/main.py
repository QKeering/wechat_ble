from app.api.partner_ringfm import router as partner_ringfm_router
from app.api.tiansui_activities import router as tiansui_activities_router
from app.api.qkeer_activities import router as qkeer_activities_router
from app.api.sleep_insight import router as sleep_insight_router, initialize_sleep_insight_schema
from app.api.partner_report_ocr import router as partner_report_ocr_router
from app.api.partner_identity import router as partner_identity_router
from app.api.hrv_reference import router as hrv_reference_router
from app.api.record_calendar import router as record_calendar_router
from app.api.women_history import router as women_history_router
from app.api.body_diary import router as body_diary_router
from pathlib import Path
import logging

import jwt
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.xiaoqing_v3_services import router as xiaoqing_v3_services_router
from app.api.xiaoqing_v3_reports import router as xiaoqing_v3_reports_router
from app.api.report_records import router as report_records_router
from app.api.xiaoqing_v3 import router as xiaoqing_v3_router
from app.api.small_plans import router as small_plans_router, initialize_small_plan_schema
from app.api.admin import router as admin_router
from app.api.app import router as app_router
from app.api.common import router as common_router
from app.api.migration import router as migration_router
from app.api.rw_debug import initialize_rw_debug_schema
from app.api.rw_debug import router as rw_debug_router
from app.api.sleepfm import router as sleepfm_router
from app.api.metabolic import router as metabolic_router, compat_router as metabolic_compat_router
from app.api.v1 import router as v1_router
from app.api.h5_xiaoqing import auth_router as h5_auth_router
from app.api.h5_xiaoqing import router as h5_xiaoqing_router
from app.api.h5_xiaoqing_actions import router as h5_xiaoqing_actions_router
from app.api.h5_ringfm_proxy import router as h5_ringfm_proxy_router
from app.api.openapi_partner import router as openapi_partner_router
from app.core.config import settings
from app.core.responses import error
from app.core.security import LOGIN_USER_CLAIM, decode_java_token, strip_token
from app.db.redis import redis_client
from app.services.app_auth import AppAuthError
from app.services.ai_growth import initialize_schema as initialize_ai_growth_schema
from app.services.metabolic_business import initialize_schema as initialize_metabolic_schema
from app.services.ai_lab import initialize_schema as initialize_ai_lab_schema
from app.services.family import initialize_schema as initialize_family_schema
from app.services.feedback import initialize_schema as initialize_feedback_schema
from app.services.health import initialize_health_schema
from app.services.h5_xiaoqing_actions import initialize_schema as initialize_h5_xiaoqing_schema
from app.services.ring_size_records import initialize_schema as initialize_ring_size_record_schema
from app.services.partner_openapi import initialize_schema as initialize_partner_openapi_schema
from app.services.ppg_sampling import initialize_schema as initialize_ppg_sampling_schema
from app.db.session import SessionLocal
from app.services.profile_schema import initialize_profile_schema
from app.services.device_color import initialize_device_color_schema

logger = logging.getLogger("qkeer.app")


PUBLIC_ADMIN_PATHS = {
    "/admin",
    "/admin/captchaImage",
    "/admin/login",
    "/admin/register",
}
PUBLIC_ADMIN_PREFIXES = (
    "/admin/files/",
)
PROTECTED_ADMIN_PREFIXES = (
    "/admin",
    "/common/",
)
API_PREFIX = "/api"
API_ADMIN_COMPAT_PREFIXES = (
    "/api/admin",
    "/api/common/",
    "/api/system/",
    "/api/monitor/",
    "/api/tool/",
)


def create_app() -> FastAPI:
    try:
        initialize_ai_lab_schema()
        initialize_ai_growth_schema()
        with SessionLocal() as db:
            initialize_sleep_insight_schema(db)
            initialize_small_plan_schema(db)
            initialize_profile_schema(db)
            initialize_device_color_schema(db)
            initialize_ppg_sampling_schema(db)
            initialize_health_schema(db)
            initialize_feedback_schema(db)
            initialize_family_schema(db)
            initialize_ring_size_record_schema(db)
            initialize_rw_debug_schema(db)
            initialize_h5_xiaoqing_schema(db)
            initialize_partner_openapi_schema(db)
    except Exception as exc:
        logger.exception("startup schema initialization failed: %s", exc)
    if settings.metabolic_enabled_user_ids.strip():
        try:
            with SessionLocal() as db:
                initialize_metabolic_schema(db)
        except Exception as exc:
            logger.error("metabolic schema unavailable: %s", type(exc).__name__)
    app = FastAPI(title=settings.app_name)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def ruoyi_admin_path_compat(request: Request, call_next):
        if request.url.path.startswith(API_ADMIN_COMPAT_PREFIXES):
            compat_path = request.url.path[len(API_PREFIX):] or "/"
            request.scope["path"] = compat_path
            request.scope["raw_path"] = compat_path.encode()
        path = request.scope["path"]
        if path.startswith(("/system/", "/monitor/", "/tool/")):
            request.scope["path"] = "/admin" + path
            request.scope["raw_path"] = request.scope["path"].encode()
        path = request.scope["path"]
        if (
            request.method != "OPTIONS"
            and path.startswith(PROTECTED_ADMIN_PREFIXES)
            and path not in PUBLIC_ADMIN_PATHS
            and not path.startswith(PUBLIC_ADMIN_PREFIXES)
        ):
            token = strip_token(request.headers.get("Authorization") or request.headers.get("token"))
            if not token:
                return JSONResponse(status_code=200, content=error("未登录或登录已过期", code=401))
            try:
                claims = decode_java_token(token)
                token_uuid = claims.get(LOGIN_USER_CLAIM)
                redis = redis_client()
                if not token_uuid or redis is None or redis.get(f"qkeer:login_tokens:{token_uuid}") is None:
                    raise ValueError("login token expired")
            except (jwt.InvalidTokenError, ValueError):
                return JSONResponse(status_code=200, content=error("未登录或登录已过期", code=401))
        return await call_next(request)

    legacy_ota_dir = settings.upload_path / "ota"
    legacy_ota_dir.mkdir(parents=True, exist_ok=True)
    Path("uploads/ota").mkdir(parents=True, exist_ok=True)
    Path("uploads/avatar").mkdir(parents=True, exist_ok=True)
    Path("uploads/app").mkdir(parents=True, exist_ok=True)
    Path("uploads/common").mkdir(parents=True, exist_ok=True)
    # Legacy public OTA path. Keep /admin/files/ota mounted as an alias so
    # packages uploaded by the interim FastAPI version remain downloadable.
    Path("uploads/activity_media").mkdir(parents=True, exist_ok=True)
    app.mount("/profile/activities", StaticFiles(directory="uploads/activity_media"), name="activity-media")
    app.mount("/profile/ota", StaticFiles(directory=legacy_ota_dir), name="profile-ota-files")
    app.mount("/admin/files/ota", StaticFiles(directory="uploads/ota"), name="ota-files")
    app.mount("/admin/files/avatar", StaticFiles(directory="uploads/avatar"), name="avatar-files")
    app.mount("/app/files", StaticFiles(directory="uploads/app"), name="app-files")
    app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
    app.include_router(migration_router)
    app.include_router(common_router)
    app.include_router(qkeer_activities_router)
    app.include_router(admin_router)
    # Register concrete /app routes before app_router's /app/{path:path}
    # migration fallback, otherwise the fallback returns 501 first.
    app.include_router(rw_debug_router)
    app.include_router(h5_auth_router)
    # Production routes /app/* to FastAPI while /h5/* may be handled by the
    # static H5 site. Keep the original H5 routes for compatibility and expose
    # equivalent /app/h5/* aliases before app_router's /app/{path:path}
    # fallback so the H5 can reliably reach the API through the existing proxy.
    app.include_router(metabolic_compat_router, prefix="/app")
    app.include_router(h5_xiaoqing_router, prefix="/app")
    app.include_router(h5_xiaoqing_actions_router, prefix="/app")
    app.include_router(h5_ringfm_proxy_router, prefix="/app")
    app.include_router(metabolic_router)
    # Specific App routes must precede app_router's /{path:path} fallback.
    app.include_router(xiaoqing_v3_services_router)
    app.include_router(report_records_router)
    app.include_router(xiaoqing_v3_reports_router)
    app.include_router(xiaoqing_v3_router)
    app.include_router(women_history_router)
    app.include_router(record_calendar_router)
    app.include_router(hrv_reference_router)
    app.include_router(body_diary_router)
    app.include_router(small_plans_router)
    app.include_router(tiansui_activities_router)
    app.include_router(partner_ringfm_router)
    app.include_router(sleep_insight_router)
    app.include_router(app_router)
    app.include_router(metabolic_compat_router)
    app.include_router(h5_xiaoqing_router)
    app.include_router(h5_xiaoqing_actions_router)
    app.include_router(h5_ringfm_proxy_router)
    app.include_router(v1_router)
    app.include_router(sleepfm_router)
    # Partner routes intentionally remain outside /app and use real HTTP
    # status codes, unlike the legacy App response envelope.
    app.include_router(openapi_partner_router)
    app.include_router(partner_identity_router)
    app.include_router(partner_report_ocr_router)

    @app.get("/")
    def root():
        return {
            "status": "ok",
            "name": settings.app_name,
            "docs": "/docs",
            "health": "/health",
            "adminApi": "/admin",
        }

    @app.get("/admin")
    def admin_root():
        return {"status": "ok", "name": settings.app_name}

    @app.get("/health")
    def health_check():
        return {"status": "ok"}

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError):
        if _.url.path.startswith("/app/health/metabolic"):
            fields = sorted({".".join(str(part) for part in item.get("loc", ()) if not isinstance(part, int)) + ":" + str(item.get("type", "invalid")) for item in exc.errors()})[:8]
            return JSONResponse(status_code=422, content={"detail": {"code": "metabolic_invalid_fields", "message": "提交参数校验失败：" + "；".join(fields)}})
        return JSONResponse(status_code=200, content=error(f"参数校验失败: {exc.errors()}"))

    @app.exception_handler(AppAuthError)
    async def app_auth_exception_handler(_: Request, exc: AppAuthError):
        from app.services.app_auth import auth_error_response
        return JSONResponse(status_code=200, content=auth_error_response(exc,default_code=401))

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception):
        return JSONResponse(status_code=200, content=error(str(exc)))

    return app


app = create_app()
