"""One-pass resumable bioage enrollment. Default: inspect, no upstream writes.

Run from the backend root: python -m scripts.backfill_bioage_onboarding
Use --execute only in the configured service environment. No consent is granted
by this tool; missing/new-version consent requires the user's own confirmation.
"""
import argparse
import json
from collections import Counter

from sqlalchemy import text

from app.db.session import SessionLocal
from app.services import app_auth, bioage_client, bioage_consent, bioage_onboarding


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--after-id", type=int, default=0)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.limit <= 1000:
        parser.error("limit must be 1..1000")
    if args.execute and not bioage_client.is_configured():
        parser.error("upstream service configuration is incomplete")
    counts = Counter()
    cursor = args.after_id
    with SessionLocal() as db:
        ids = db.execute(text("SELECT id FROM app_user WHERE del_flag=0 AND id>:cursor ORDER BY id LIMIT :limit"),
                         {"cursor": cursor, "limit": args.limit}).scalars().all()
        for user_id in ids:
            cursor = int(user_id)
            user = app_auth.user_by_id(db, cursor)
            if not user or user.get("status") not in (None, 0, "0"):
                counts["skipped_inactive"] += 1
                continue
            try:
                bioage_onboarding.profile_for(user)
                if not bioage_consent.is_current(bioage_consent.get_consent(db, cursor)):
                    counts["waiting_consent"] += 1
                elif args.execute:
                    counts[bioage_onboarding.initialize(db, user)["state"]] += 1
                else:
                    counts["eligible"] += 1
            except bioage_client.BioageError as exc:
                counts["waiting_profile" if exc.detail == "profile_incomplete" else "failed"] += 1
            except Exception:
                db.rollback()
                counts["failed"] += 1
    # No names, birthdays, consent bodies, or credentials in stdout.
    print(json.dumps({"execute": args.execute, "nextCursor": cursor, "counts": dict(counts),
                      "resume": "Successful jobs persist; rerun from the original cursor to retry failures."}))


if __name__ == "__main__":
    main()
