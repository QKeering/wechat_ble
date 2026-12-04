"""Check PPG 1.2 capabilities; optionally re-evaluate an authorized app user."""
import argparse
import json
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", help="Read service dotenv safely; never source it as shell code")
    parser.add_argument("--user-id", type=int)
    parser.add_argument("--recalculate", action="store_true")
    parser.add_argument("--request-key", help="Reuse this key for retries of this exact operation")
    args = parser.parse_args()
    if args.recalculate and (args.user_id is None or not args.request_key):
        parser.error("--recalculate requires --user-id and --request-key")
    if args.request_key and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,60}", args.request_key):
        parser.error("request-key must be 1..61 alphanumeric/underscore/dot/hyphen characters")
    from app.core.config import Settings, settings
    if args.env_file:
        configured = Settings(_env_file=args.env_file)
        for name in Settings.model_fields:
            setattr(settings, name, getattr(configured, name))
    # The model may take longer than a simple latest query.
    settings.bioage_timeout_seconds = max(120, settings.bioage_timeout_seconds)
    from app.services import bioage_client
    try:
        capability = bioage_client.capabilities()
        print(json.dumps({"capabilities": capability}, ensure_ascii=False), flush=True)
        if capability.get("processingVersion") != "ppg-age-research-1.2" or not capability.get("perWindowDiagnostics"):
            raise SystemExit("STOP: upstream PPG 1.2 diagnostics are not confirmed; no recalculation submitted")
        if args.recalculate:
            from app.db.session import SessionLocal
            from app.services import app_auth, bioage_consent
            with SessionLocal() as db:
                user = app_auth.user_by_id(db, args.user_id)
                if not user or user.get("status") not in (None, 0, "0"):
                    raise SystemExit("STOP: app user is unavailable")
                if not bioage_consent.is_current(bioage_consent.get_consent(db, args.user_id)):
                    raise SystemExit("STOP: current explicit bioage consent is required")
            # Server-only stable mapping and real partition match existing PPG.
            # This does not grant consent, upload measurements or edit profiles.
            report = bioage_client.assess(args.user_id, {
                "schema_version": "app-bioage-1.0", "data_kind": "real",
                "idempotency_key": f"diag-u{args.user_id}-{args.request_key}", "observations": [],
            })
            latest = bioage_client.latest(args.user_id, "real")
            print(json.dumps({"assessmentId": report["assessmentId"], "ppgStatus": report["ppgStatus"],
                "value": report["ppgAge"], "releaseStatus": report["releaseStatus"],
                "quality": report["ppgQuality"], "selection": report["ppgSelection"],
                "policy": report["ppgPolicy"], "window": report["ppgWindow"],
                "latestAssessmentId": latest["assessmentId"],
                "latestMatches": report["assessmentId"] == latest["assessmentId"]}, ensure_ascii=False, indent=2))
    except bioage_client.BioageError as exc:
        print(json.dumps({"status": exc.status, "code": exc.detail, "message": str(exc),
                          "requestId": exc.request_id}, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
