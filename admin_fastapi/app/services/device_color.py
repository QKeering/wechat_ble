"""Device color persistence and defaults for the admin device form."""
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session


def initialize_device_color_schema(db: Session) -> None:
    inspector = inspect(db.get_bind())
    if not inspector.has_table("device"):
        return
    if "color" not in {column["name"] for column in inspector.get_columns("device")}:
        db.execute(text("ALTER TABLE device ADD COLUMN color VARCHAR(32) NOT NULL DEFAULT '白色'"))
        db.commit()


def normalize_device_color(payload: dict, *, creating: bool = False) -> dict:
    result = dict(payload)
    if creating or "color" in result:
        color = str(result.get("color") or "").strip() or "白色"
        if len(color) > 32:
            raise ValueError("颜色不能超过32个字符")
        result["color"] = color
    return result
