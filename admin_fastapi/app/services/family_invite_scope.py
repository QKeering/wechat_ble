"""Optional explicit invite scopes; legacy invites retain their existing contract."""
import json
from sqlalchemy import Column, MetaData, String, Text, Table, inspect, select

PROTOCOL = "family-scope-v1"
KEYS = ("vitalSigns", "sleep", "motion", "alerts", "aiSummary", "deviceStatus")
LABELS = ("生命体征", "睡眠数据", "活动数据", "提醒记录", "AI摘要", "设备状态")
metadata = MetaData()
scopes = Table("family_invite_scope", metadata,
               Column("invite_code", String(64), primary_key=True),
               Column("permissions", Text, nullable=False))


def validate(payload):
    if "permissionScope" not in payload:
        return None
    if payload.get("scopeProtocol") != PROTOCOL:
        raise ValueError("请使用支持明确共享范围的客户端")
    # A self-share invitation may set its own scope, never another person's relation.
    if int(payload.get("inviteType") or payload.get("invite_type") or 1) != 1 or any(payload.get(k) for k in (
        "elderUserId", "elder_user_id", "elderProfileId", "elder_profile_id", "relationId", "relation_id"
    )):
        raise ValueError("当前邀请类型不支持自定义共享范围")
    value = payload["permissionScope"]
    if not isinstance(value, dict) or set(value) - set(KEYS) or any(type(v) is not bool for v in value.values()):
        raise ValueError("共享范围必须为明确的项目开关")
    return {key: value.get(key, False) for key in KEYS}


def prepare(db):
    metadata.create_all(db.get_bind(), checkfirst=True)


def save(db, code, permissions):
    db.execute(scopes.insert().values(invite_code=code, permissions=json.dumps(permissions)))


def read(db, code):
    if not inspect(db.get_bind()).has_table(scopes.name):
        return None
    raw = db.execute(select(scopes.c.permissions).where(scopes.c.invite_code == code)).scalar_one_or_none()
    if raw is None:
        return None
    value = json.loads(raw)
    if not isinstance(value, dict) or set(value) != set(KEYS) or any(type(v) is not bool for v in value.values()):
        raise ValueError("邀请范围读取失败，请重新生成邀请")
    return value


def summary(value):
    labels = [label for key, label in zip(KEYS, LABELS) if value[key]]
    return "允许查看：" + ("、".join(labels) if labels else "不共享任何项目") + "。持续至撤回；不能修改对方资料或设备设置。"
