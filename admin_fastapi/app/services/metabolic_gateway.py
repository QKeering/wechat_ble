"""Metabolic-only upstream transport. Credentials never cross the business API."""
from __future__ import annotations

import base64
import json
import re
import socket
import hashlib
import hmac
import urllib.error
import urllib.request
from typing import Any

from app.core.config import settings

ROOT = "/api/app-metabolic-v1"
MAX_BODY = 20 * 1024 * 1024


class MetabolicError(RuntimeError):
    def __init__(self, message: str, *, status: int = 503, detail: str = "metabolic_unavailable", request_id: str | None = None):
        super().__init__(message)
        self.status, self.detail, self.request_id = status, detail, request_id


def credentials() -> tuple[str, str, str]:
    # Existing deployments may share the original RingFM service account.
    explicit = (settings.metabolic_basic_username, settings.metabolic_basic_password, settings.metabolic_user_hash_secret)
    if any(explicit):
        return explicit  # Never combine half of two different service accounts.
    return (getattr(settings, "bioage_basic_username", ""), getattr(settings, "bioage_basic_password", ""), getattr(settings, "bioage_user_hash_secret", ""))


def user_key(user_id: int) -> str:
    secret = credentials()[2]
    if not secret or secret == "change-me":
        raise MetabolicError("代谢用户映射尚未配置", detail="metabolic_not_configured")
    digest = hmac.new(secret.encode(), f"qkeer-app-user:{int(user_id)}".encode(), hashlib.sha256).hexdigest()
    return "qk_" + digest[:40]


def request(path: str, *, method: str = "GET", payload: dict | None = None, pdf: bool = False) -> tuple[bytes, str]:
    username, password, secret = credentials()
    if not username or not password or not secret or secret == "change-me":
        raise MetabolicError("代谢服务尚未配置", detail="metabolic_not_configured")
    if not path.startswith("/") or "://" in path:
        raise ValueError("relative metabolic path required")
    credential = base64.b64encode(f"{username}:{password}".encode()).decode()
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode() if payload is not None else None
    if body and len(body) > 10 * 1024 * 1024:
        raise MetabolicError("数据批次过大", status=413, detail="metabolic_batch_too_large")
    req = urllib.request.Request(settings.metabolic_base_url.rstrip("/") + ROOT + path, data=body, method=method,
        headers={"Authorization": f"Basic {credential}", "Accept": "application/pdf" if pdf else "application/json",
                 **({"Content-Type": "application/json"} if body is not None else {})})
    # Never forward Basic credentials across an upstream redirect.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=settings.metabolic_timeout_seconds) as response:
            content = response.read(MAX_BODY + 1)
            if len(content) > MAX_BODY:
                raise MetabolicError("代谢响应超过允许大小", status=502, detail="metabolic_response_too_large")
            return content, str(response.headers.get("Content-Type") or "")
    except urllib.error.HTTPError as exc:
        code, request_id = "metabolic_upstream_error", exc.headers.get("X-Request-ID") if exc.headers else None
        try:
            value = json.loads(exc.read(4096))
            raw_code = value.get("error") or value.get("code") or ""
            if isinstance(raw_code, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", raw_code):
                code = raw_code
            candidate = value.get("request_id")
            if isinstance(candidate, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", candidate):
                request_id = candidate
        except (ValueError, AttributeError):
            pass
        status = 502 if exc.code == 401 else exc.code if exc.code in {403, 404, 409, 413, 422, 429, 503} else 502
        raise MetabolicError("代谢服务暂不可用" if status >= 500 else "代谢请求需核查授权或资料",
            status=status, detail=code, request_id=request_id) from exc
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        raise MetabolicError("结果暂未确认，请查询原操作", detail="metabolic_result_unknown") from exc


def json_request(path: str, *, method: str = "GET", payload: dict | None = None) -> dict[str, Any]:
    raw, _ = request(path, method=method, payload=payload)
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise MetabolicError("代谢响应格式无效", status=502, detail="metabolic_invalid_response") from exc
    if not isinstance(result, dict):
        raise MetabolicError("代谢响应格式无效", status=502, detail="metabolic_invalid_response")
    return result
