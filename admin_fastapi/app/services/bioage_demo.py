"""Compatibility shim: online account-specific demo output was retired2026-10-29.
All accounts now follow authenticated real measurement and display correction.
Keep this module so older route imports remain safe during staged deployment.
"""


def report_for(user: dict) -> dict | None:
    return None
