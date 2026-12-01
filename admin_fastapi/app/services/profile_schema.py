"""Nullable waist measurement for Mini Program basic profiles."""
from sqlalchemy import inspect, text


def initialize_profile_schema(db):
    inspector = inspect(db.get_bind())
    if inspector.has_table("app_user") and "waist" not in {c["name"] for c in inspector.get_columns("app_user")}:
        db.execute(text("ALTER TABLE app_user ADD COLUMN waist DECIMAL(5,1) NULL"))
        db.commit()

    if inspector.has_table("app_user") and "profile_measured_at" not in {c["name"] for c in inspect(db.get_bind()).get_columns("app_user")}:
        db.execute(text("ALTER TABLE app_user ADD COLUMN profile_measured_at VARCHAR(40) NULL"))
        db.commit()
