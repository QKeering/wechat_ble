import json
import hashlib
import hmac
import logging
import random
import string
import time
from datetime import date, datetime
from typing import Any
from uuid import uuid4

import jwt
from redis import Redis
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import strip_token
from app.services.crud import camelize_dict, clean_payload, get_table

LOGIN_TOKEN_KEY = "qkeer:login_tokens:"
PHONE_CODE_KEY = "qkeer:app_phone_code:"
REVIEW_LOGIN_FAIL_KEY = "qkeer:app_review_login_fails:"
REVIEW_LOGIN_MAX_FAILS = 20
REVIEW_LOGIN_FAIL_TTL_SECONDS = 15 * 60
DEVICE_LINK_SERVICE_KEY = "qkeer:device_link_service:"
DEVICE_NAME_KEY = "qkeer:device_name:"
DEVICE_BLE_NAME_KEY = "qkeer:device_ble_name:"
DEVICE_IDENTITY_CLEANUP_KEY = "qkeer:device_identity_cleanup:v2:"
H5_TICKET_KEY = "qkeer:h5_ticket:"
H5_SESSION_TTL_SECONDS = 30 * 60


class AppAuthError(Exception):
    pass


ACCOUNT_CANCELLED_STATUS = 2


class AccountCancelledError(AppAuthError):
    def __init__(self):
        super().__init__('账号已注销')


def ensure_account_active(user):
    if user and str(user.get('status')) == str(ACCOUNT_CANCELLED_STATUS):
        raise AccountCancelledError()


def auth_error_response(exc, default_code=500):
    from app.core.responses import error
    if isinstance(exc, AccountCancelledError):
        response=error(str(exc),code=410,data={'accountStatus':'cancelled'})
        response['errorCode']='ACCOUNT_CANCELLED'
        return response
    return error(str(exc),code=default_code)


def cancel_account(db, user_id):
    # Retain identity links so future sign-in cannot silently create a new user.
    user=user_by_id(db,int(user_id))
    if not user:raise AppAuthError('用户不存在')
    if str(user.get('status')) != str(ACCOUNT_CANCELLED_STATUS):
        result=db.execute(text('''UPDATE app_user SET status=:status,update_time=CURRENT_TIMESTAMP
            WHERE id=:owner AND del_flag=0'''),{'status':ACCOUNT_CANCELLED_STATUS,'owner':int(user_id)})
        if result.rowcount!=1:db.rollback();raise AppAuthError('账号状态已变化，请重试')
        db.commit()
    return {'accountStatus':'cancelled','dataRetained':True}


def row_to_user(row: Any) -> dict[str, Any] | None:
    return camelize_dict(dict(row._mapping)) if row else None


def user_by_id(db: Session, user_id: int) -> dict[str, Any] | None:
    row = db.execute(text("select * from app_user where id=:id and del_flag=0"), {"id": user_id}).first()
    return row_to_user(row)


def user_by_open_id(db: Session, open_id: str) -> dict[str, Any] | None:
    row = db.execute(text("select * from app_user where open_id=:open_id and del_flag=0 limit 1"), {"open_id": open_id}).first()
    return row_to_user(row)


def user_by_phone(db: Session, phone: str) -> dict[str, Any] | None:
    row = db.execute(text("select * from app_user where phone=:phone and del_flag=0 limit 1"), {"phone": phone}).first()
    return row_to_user(row)


def default_code(phone: str | None = None) -> str:
    tail = (phone or "0000")[-4:]
    return "RING" + tail + "".join(random.choice(string.digits) for _ in range(4))


def shadow_phone_for_open_id(open_id: str | None) -> str:
    """Return a stable, non-real 11-digit phone used by phone-NOT-NULL schemas."""
    normalized = str(open_id or "").strip()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    suffix = int(digest[:16], 16) % 10_000_000_000
    return f"9{suffix:010d}"


def is_shadow_phone(value: Any) -> bool:
    normalized = str(value or "").strip()
    return len(normalized) == 11 and normalized.isdigit() and normalized.startswith("9")


def create_user(
    db: Session,
    open_id: str | None = None,
    phone: str | None = None,
    *,
    commit: bool = True,
) -> dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    stored_phone = str(phone or "").strip() or shadow_phone_for_open_id(open_id)
    tail = (phone or open_id or "0000")[-4:]
    values = {
        "code": default_code(phone or open_id),
        "open_id": open_id,
        "phone": stored_phone,
        "nick_name": f"用户{tail}",
        "sex": 2,
        "birthday": date(1990, 1, 1),
        "height": 170,
        "weight": 65,
        "status": 0,
        "avatar": f"/profile/state/avatar/avatar{random.randint(0, 8):02d}.png",
        "register_time": now,
        "create_time": now,
        "update_time": now,
    }
    table = get_table("app_user")
    result = db.execute(table.insert().values(**values))
    user_id = int(result.inserted_primary_key[0])
    init_user_defaults(db, user_id)
    if commit:
        db.commit()
    else:
        db.flush()
    user = user_by_id(db, user_id)
    if not user:
        raise AppAuthError("用户创建失败")
    return user


def bind_open_id(db: Session, user_id: int, open_id: str) -> None:
    """Bind one WeChat identity to exactly one active app account.

    The cleanup and target update intentionally share the caller's transaction,
    so an existing account cannot keep the same OpenID after a phone rebind.
    Detached accounts use qkeer_<id> because production open_id is NOT NULL.
    These placeholders are not WeChat identities; account data stays in place.
    """
    normalized_open_id = str(open_id or "").strip()
    if not normalized_open_id:
        return
    db.execute(
        text(
            """
            update app_user
            set open_id=concat('qkeer_', id), update_time=now()
            where open_id=:open_id and id<>:user_id
            """
        ),
        {"open_id": normalized_open_id, "user_id": int(user_id)},
    )
    db.execute(
        text("update app_user set open_id=:open_id, update_time=now() where id=:user_id"),
        {"open_id": normalized_open_id, "user_id": int(user_id)},
    )


def init_user_defaults(db: Session, user_id: int) -> None:
    if db.execute(text("select count(*) from user_goal where user_id=:user_id"), {"user_id": user_id}).scalar() == 0:
        db.execute(
            text("insert into user_goal(user_id, sleep, step, calorie, motion_time) values(:user_id, 8, 8000, 2000, 30)"),
            {"user_id": user_id},
        )
    if db.execute(text("select count(*) from user_card_config where user_id=:user_id"), {"user_id": user_id}).scalar() == 0:
        defaults = [
            ("HEALTH", "sleep", 1, 1),
            ("HEALTH", "heartRate", 1, 2),
            ("HEALTH", "bloodOxygen", 1, 3),
            ("ACTIVITY", "step", 1, 1),
        ]
        for card_group, item_key, enable, card_order in defaults:
            db.execute(
                text(
                    """
                    insert into user_card_config(user_id, card_group, item_key, enable, card_order)
                    values(:user_id, :card_group, :item_key, :enable, :card_order)
                    """
                ),
                {"user_id": user_id, "card_group": card_group, "item_key": item_key, "enable": enable, "card_order": card_order},
            )


def create_token(redis: Redis | None, user: dict[str, Any]) -> str:
    ensure_account_active(user)
    token_uuid = str(uuid4())
    login_time = int(time.time() * 1000)
    expire_time = login_time + settings.app_token_expire_minutes * 60 * 1000
    token = jwt.encode({"app_login_user_key": token_uuid, "sub": user.get("phone") or user.get("openId") or str(user["id"])}, settings.token_secret, algorithm="HS512")
    payload = {
        "userId": user["id"],
        "token": token_uuid,
        "loginTime": login_time,
        "expireTime": expire_time,
        "user": user,
        "permissions": [],
    }
    if redis:
        redis.setex(f"{LOGIN_TOKEN_KEY}{token_uuid}", settings.app_token_expire_minutes * 60, json.dumps(payload, ensure_ascii=False, default=str))
    return token


def create_h5_ticket(
    redis: Redis | None,
    user: dict[str, Any],
    scene_id: str | None = None,
    ringfm_access_token: str | None = None,
) -> dict[str, Any]:
    if redis is None:
        raise AppAuthError("H5 会话服务不可用")
    # Most mini-program builds forward the current app token in Authorization,
    # but older/proxied clients may authenticate the dependency successfully
    # without leaving that header available here. In that case mint a fresh app
    # token for the already authenticated user so RingFM still receives the same
    # user identity. Never fall back to a fixed user id.
    bound_ringfm_token = str(ringfm_access_token or "").strip() or create_token(redis, user)
    ticket = uuid4().hex
    expires_in = 5 * 60
    redis.setex(
        f"{H5_TICKET_KEY}{ticket}",
        expires_in,
        json.dumps({
            "userId": int(user["id"]),
            "sceneId": scene_id or "",
            "createdAt": int(time.time()),
            # RingFM currently validates the original QKeer app access token,
            # while the rest of the H5 uses a dedicated short-lived session.
            # Bind it to the single-use ticket and never log it.
            "ringfmAccessToken": bound_ringfm_token,
        }),
    )
    return {"ticket": ticket, "expiresIn": expires_in}


def exchange_h5_ticket(db: Session, redis: Redis | None, ticket: str) -> dict[str, Any]:
    if redis is None:
        raise AppAuthError("H5 会话服务不可用")
    key = f"{H5_TICKET_KEY}{ticket}"
    raw = redis.get(key)
    if raw is None:
        raise AppAuthError("H5 ticket 无效或已过期")
    # Ticket is single-use. Delete before issuing a session to prevent replay.
    redis.delete(key)
    try:
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else str(raw))
        user_id = int(payload["userId"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AppAuthError("H5 ticket 数据无效") from exc
    user = user_by_id(db, user_id)
    if not user:
        raise AppAuthError("H5 用户不存在")
    ensure_account_active(user)
    token_uuid = str(uuid4())
    now_ms = int(time.time() * 1000)
    expire_ms = now_ms + H5_SESSION_TTL_SECONDS * 1000
    token = jwt.encode(
        {"app_login_user_key": token_uuid, "sub": str(user_id), "tokenType": "qkeer-h5"},
        settings.token_secret,
        algorithm="HS512",
    )
    redis.setex(
        f"{LOGIN_TOKEN_KEY}{token_uuid}",
        H5_SESSION_TTL_SECONDS,
        json.dumps({
            "userId": user_id,
            "token": token_uuid,
            "loginTime": now_ms,
            "expireTime": expire_ms,
            "audience": "qkeer-h5",
            "sceneId": payload.get("sceneId") or "",
            "ringfmAccessToken": payload.get("ringfmAccessToken") or "",
        }, ensure_ascii=False),
    )
    return {
        "sessionToken": token,
        "ringfmAccessToken": payload.get("ringfmAccessToken") or "",
        "expiresIn": H5_SESSION_TTL_SECONDS,
        "sceneId": payload.get("sceneId") or "",
    }


def ringfm_token_from_h5_session(redis: Redis | None, token: str | None, user_id: int) -> str:
    """Resolve the upstream app token from an authenticated H5 session."""
    normalized = strip_token(token)
    if not normalized or redis is None:
        raise AppAuthError("H5 登录状态无效")
    try:
        claims = jwt.decode(normalized, settings.token_secret, algorithms=["HS512"])
    except jwt.InvalidTokenError as exc:
        raise AppAuthError("H5 登录状态无效") from exc
    if claims.get("tokenType") != "qkeer-h5":
        raise AppAuthError("仅支持 H5 会话访问")
    user_key = claims.get("app_login_user_key")
    raw = redis.get(f"{LOGIN_TOKEN_KEY}{user_key}") if user_key else None
    if raw is None:
        raise AppAuthError("H5 登录状态已过期")
    try:
        session = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else str(raw))
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AppAuthError("H5 登录状态无效") from exc
    if int(session.get("userId") or 0) != int(user_id):
        raise AppAuthError("H5 用户身份不匹配")
    upstream_token = str(session.get("ringfmAccessToken") or "").strip()
    if not upstream_token:
        raise AppAuthError("RingFM 登录凭证缺失，请从小程序重新进入")
    return upstream_token


def record_login(db: Session, user_id: int, ip: str | None = None) -> None:
    db.execute(
        text("update app_user set last_ip=:ip, last_login_time=now(), update_time=now() where id=:id"),
        {"id": user_id, "ip": ip or ""},
    )
    db.commit()


def constant_time_equals(left: Any, right: Any) -> bool:
    return hmac.compare_digest(str(left or "").encode("utf-8"), str(right or "").encode("utf-8"))


def is_review_login(phone: str | None, code: str | None) -> bool:
    """App store review account: the fixed code works only for the configured phone.

    Fails closed unless APP_REVIEW_LOGIN_ENABLED, phone and code are all set.
    The code is never logged.
    """
    if not is_review_login_phone(phone):
        return False
    expected_code = str(settings.app_review_login_code or "").strip()
    if not expected_code:
        return False
    return constant_time_equals(str(code or "").strip(), expected_code)


def is_review_login_phone(phone: str | None) -> bool:
    if not settings.app_review_login_enabled:
        return False
    expected_phone = str(settings.app_review_login_phone or "").strip()
    if not expected_phone:
        return False
    return constant_time_equals(str(phone or "").strip(), expected_phone)


def _review_fail_key(phone: str) -> str:
    return f"{REVIEW_LOGIN_FAIL_KEY}{phone}"


def _review_fail_count(redis: Redis, phone: str) -> int:
    raw = redis.get(_review_fail_key(phone))
    if raw is None:
        return 0
    return int(raw.decode("utf-8") if isinstance(raw, bytes) else raw)


def review_login_locked(redis: Redis, phone: str) -> bool:
    return _review_fail_count(redis, phone) >= REVIEW_LOGIN_MAX_FAILS


def record_review_login_failure(redis: Redis, phone: str) -> None:
    # The fixed review code never expires, so cap wrong attempts to keep the
    # 6-digit code from being brute-forced while it is enabled.
    count = _review_fail_count(redis, phone) + 1
    redis.setex(_review_fail_key(phone), REVIEW_LOGIN_FAIL_TTL_SECONDS, str(count))


def clear_review_login_failures(redis: Redis, phone: str) -> None:
    redis.delete(_review_fail_key(phone))


def login_by_phone(db: Session, redis: Redis | None, phone: str, code: str | None, open_id: str | None, ip: str | None = None) -> str:
    phone = str(phone or "").strip()
    code = str(code or "").strip()
    if redis is None:
        raise AppAuthError("验证码服务不可用")
    review_phone = is_review_login_phone(phone)
    if review_phone and review_login_locked(redis, phone):
        raise AppAuthError("尝试次数过多，请稍后再试")
    if is_review_login(phone, code):
        clear_review_login_failures(redis, phone)
        logging.getLogger(__name__).info("app review login used")
    else:
        cached = redis.get(f"{PHONE_CODE_KEY}{phone}")
        if cached is None:
            if review_phone:
                record_review_login_failure(redis, phone)
            raise AppAuthError("验证码已失效")
        expected = cached.decode("utf-8") if isinstance(cached, bytes) else str(cached)
        if not constant_time_equals(code, expected):
            if review_phone:
                record_review_login_failure(redis, phone)
            raise AppAuthError("验证码错误")
        redis.delete(f"{PHONE_CODE_KEY}{phone}")
    user = user_by_phone(db, phone)
    open_id = str(open_id or "").strip()
    ensure_account_active(user)
    ensure_account_active(user_by_open_id(db,open_id) if open_id else None)
    if not user:
        open_id_user = user_by_open_id(db, open_id) if open_id else None
        if open_id_user and is_shadow_phone(open_id_user.get("phone")):
            user = open_id_user
            bind_open_id(db, int(user["id"]), open_id)
            db.execute(
                text("update app_user set phone=:phone, update_time=now() where id=:id"),
                {"phone": phone, "id": int(user["id"])},
            )
            db.commit()
            user = user_by_id(db, int(user["id"])) or user
        else:
            if open_id:
                db.execute(
                    text("update app_user set open_id=concat('qkeer_', id), update_time=now() where open_id=:open_id"),
                    {"open_id": open_id},
                )
            user = create_user(db, open_id=open_id or None, phone=phone, commit=False)
            db.commit()
    elif open_id:
        bind_open_id(db, int(user["id"]), open_id)
        db.commit()
        user = user_by_id(db, int(user["id"])) or user
    record_login(db, int(user["id"]), ip)
    return create_token(redis, user)


def login_by_open_id(db: Session, redis: Redis | None, open_id: str, ip: str | None = None) -> str:
    open_id = str(open_id or "").strip()
    if not open_id:
        raise AppAuthError("openid不能为空")
    user = user_by_open_id(db, open_id)
    ensure_account_active(user)
    if not user:
        user = create_user(db, open_id=open_id)
    record_login(db, int(user["id"]), ip)
    return create_token(redis, user)


def login_by_wechat_identity(db: Session, redis: Redis | None, open_id: str, phone: str, ip: str | None = None) -> str:
    if not open_id:
        raise AppAuthError("openid不能为空")
    if not phone:
        raise AppAuthError("手机号不能为空")
    user = user_by_phone(db, phone)
    ensure_account_active(user)
    ensure_account_active(user_by_open_id(db,open_id))
    if not user:
        open_id_user = user_by_open_id(db, open_id)
        if open_id_user and is_shadow_phone(open_id_user.get("phone")):
            user = open_id_user
            bind_open_id(db, int(user["id"]), open_id)
            db.execute(
                text("update app_user set phone=:phone, update_time=now() where id=:id"),
                {"phone": phone, "id": int(user["id"])},
            )
            db.commit()
            user = user_by_id(db, int(user["id"])) or user
        else:
            db.execute(
                text("update app_user set open_id=concat('qkeer_', id), update_time=now() where open_id=:open_id"),
                {"open_id": open_id},
            )
            user = create_user(db, open_id=open_id, phone=phone, commit=False)
            db.commit()
    else:
        bind_open_id(db, int(user["id"]), open_id)
        db.commit()
        user = user_by_id(db, int(user["id"])) or user
    record_login(db, int(user["id"]), ip)
    return create_token(redis, user)


def current_user(db: Session, redis: Redis | None, token: str | None) -> dict[str, Any]:
    token = strip_token(token)
    if not token:
        raise AppAuthError("未登录或登录已过期")
    try:
        claims = jwt.decode(token, settings.token_secret, algorithms=["HS512"])
    except jwt.InvalidTokenError as exc:
        raise AppAuthError("登录状态已失效") from exc
    user_key = claims.get("app_login_user_key") or claims.get("login_user_key")
    subject = claims.get("sub")
    if not user_key or redis is None or redis.get(f"{LOGIN_TOKEN_KEY}{user_key}") is None:
        raise AppAuthError("登录状态已失效")
    if not user_key and not subject:
        raise AppAuthError("无效 token")
    if subject and subject.isdigit() and len(subject) < 10:
        user = user_by_id(db, int(subject))
    elif subject:
        user = user_by_phone(db, subject) or user_by_open_id(db, subject)
    else:
        user = None
    if not user:
        raise AppAuthError("登录用户不存在")
    ensure_account_active(user)
    return user


def update_current_user(db: Session, user_id: int, payload: dict[str, Any]) -> int:
    table = get_table("app_user")
    allowed = {key: value for key, value in payload.items() if key in {"avatar", "nickName", "birthday", "sex", "height", "weight", "waist", "profileMeasuredAt"}}
    if "waist" in allowed:
        from decimal import Decimal, InvalidOperation
        try:
            waist = Decimal(str(allowed["waist"]))
            if isinstance(allowed["waist"], bool) or not waist.is_finite() or not 40 <= waist <= 200 or waist != waist.quantize(Decimal("0.1")):
                raise ValueError()
        except (InvalidOperation, ValueError, TypeError):
            raise AppAuthError("腰围请输入40—200厘米，最多一位小数")
        allowed["waist"] = waist
    if "profileMeasuredAt" in allowed:
        try:
            measured = datetime.fromisoformat(str(allowed["profileMeasuredAt"]).replace("Z", "+00:00"))
            from datetime import timezone
            if measured.tzinfo is None or measured > datetime.now(timezone.utc):
                raise ValueError()
        except (ValueError, TypeError):
            raise AppAuthError("请填写真实的身体资料测量时间，不能晚于当前时间")
    values = clean_payload(table, allowed)
    db.execute(table.update().where(table.c.id == user_id).values(**values))
    db.commit()
    return 1
