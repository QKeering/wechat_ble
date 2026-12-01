"""Provision trusted partner records for the partner OpenAPI.

This command is for QKeer operators only.  It never prints a client secret or
an access token.  Put the client secret in PARTNER_CLIENT_SECRET instead of a
shell argument so it is not copied into command history.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# When invoked as ``python scripts/provision_partner_openapi.py``, Python puts
# ``scripts/`` (rather than the project root) on sys.path.  Add the root so the
# trusted operator command works without requiring a shell-specific PYTHONPATH.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.db.session import SessionLocal
from app.services.partner_openapi import grant_user_access, provision_partner


def _csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _optional_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone(timedelta(hours=8)))
    return parsed.replace(tzinfo=None)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Provision partner OpenAPI credentials and consent mappings")
    commands = root.add_subparsers(dest="command", required=True)
    partner = commands.add_parser("partner", help="create or update a partner service identity")
    partner.add_argument("--partner-id", required=True)
    partner.add_argument("--client-id", required=True)
    partner.add_argument("--scopes", required=True, help="comma-separated allowed scopes")
    partner.add_argument("--purposes", required=True, help="comma-separated allowed purposes")
    grant = commands.add_parser("grant", help="create or update a user consent mapping")
    grant.add_argument("--partner-id", required=True)
    grant.add_argument("--user-id", required=True, help="external user_id shared with the partner")
    grant.add_argument("--internal-user-id", required=True, type=int)
    grant.add_argument("--scopes", required=True, help="comma-separated granted scopes")
    grant.add_argument("--purpose", required=True)
    grant.add_argument("--consent-revision", required=True)
    grant.add_argument("--effective-at")
    grant.add_argument("--expires-at")
    grant.add_argument("--data-available-from")
    grant.add_argument("--data-available-to")
    return root


def main() -> int:
    args = parser().parse_args()
    with SessionLocal() as db:
        if args.command == "partner":
            secret = os.getenv("PARTNER_CLIENT_SECRET", "")
            if not secret:
                print("PARTNER_CLIENT_SECRET is required", file=sys.stderr)
                return 2
            provision_partner(
                db, partner_id=args.partner_id, client_id=args.client_id, client_secret=secret,
                allowed_scopes=_csv(args.scopes), allowed_purposes=_csv(args.purposes),
            )
            print(f"partner provisioned: {args.partner_id}")
            return 0
        grant_user_access(
            db, partner_id=args.partner_id, external_user_id=args.user_id, internal_user_id=args.internal_user_id,
            scopes=_csv(args.scopes), purpose=args.purpose, consent_revision=args.consent_revision,
            effective_at=_optional_datetime(args.effective_at), expires_at=_optional_datetime(args.expires_at),
            data_available_from=_optional_datetime(args.data_available_from),
            data_available_to=_optional_datetime(args.data_available_to),
        )
        print(f"user consent mapping provisioned: partner={args.partner_id} user={args.user_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
