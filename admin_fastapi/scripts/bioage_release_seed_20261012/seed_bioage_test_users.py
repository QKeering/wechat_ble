#!/usr/bin/env python3
"""One-time, idempotent release-test data loader for BioAge users 4 and 6.

This deliberately uses the supported app-bioage API. The BioAge service is not
stored in QKeer's MySQL database, so direct MySQL inserts would not be visible to
the production H5 and would bypass ownership, consent, snapshots and PDF creation.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


BASE_PATH = "/api/app-bioage-v1"
ASSESSMENT_BASE = datetime.fromisoformat("2026-10-13T00:30:00+08:00")
SAMPLED_BASE = datetime.fromisoformat("2026-10-13T00:00:00+08:00")
CONSENT_AT = "2026-10-11T00:00:00+08:00"
HISTORY_FROM = "2026-10-01T00:00:00+08:00"

USERS = {
    4: {"target": 36.0, "dob": "1982-10-12"},
    6: {"target": 41.0, "dob": "1977-10-12"},
}

# The package lives at <backend>/scripts/bioage_release_seed_20261012/.
# Load the backend's existing .env without printing or copying its secrets.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

LABS = {
    "albumin": (42.0, "g/L", "measurement"),
    "creatinine": (70.0, "umol/L", "measurement"),
    "glucose": (5.0, "mmol/L", "measurement"),
    "crp": (0.1, "mg/dL", "measurement"),
    "lymphocytes": (30.0, "%", "percentage"),
    "mcv": (90.0, "fL", "measurement"),
    "rdw_cv": (13.0, "%", "rdw_cv"),
    "alp": (65.0, "U/L", "measurement"),
}


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value or value.startswith("<"):
        raise RuntimeError(f"缺少生产环境变量 {name}")
    return value


def app_user_key(user_id: int, secret: str) -> str:
    digest = hmac.new(
        secret.strip().encode("utf-8"),
        f"qkeer-app-user:{int(user_id)}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"qk_{digest[:40]}"


def expected_pheno_age(actual_age: float, wbc: float) -> float:
    """Published clinical PhenoAge equation, used only to validate the synthetic fixture."""
    xb = (
        -19.907 - 0.0336 * 42.0 + 0.0095 * 70.0 + 0.1953 * 5.0
        + 0.0954 * math.log(0.1) - 0.012 * 30.0 + 0.0268 * 90.0
        + 0.3306 * 13.0 + 0.00188 * 65.0 + 0.0554 * wbc + 0.0804 * actual_age
    )
    mortality = 1 - math.exp(-math.exp(xb) * 120)
    return 141.50225 + math.log(-0.00553 * math.log(1 - mortality)) / 0.090165


def payload_for(user_id: int, secret: str, *, attempt: int, wbc: float) -> dict[str, Any]:
    spec = USERS[user_id]
    prefix = f"QKEER-RELEASE-U{user_id}-20261013-CAL2-{attempt:02d}"
    # Consent is immutable in the upstream service. Reuse the exact references
    # and content created by the initial V1 fixture; only observations and the
    # assessment snapshot vary during calibration.
    consent_prefix = f"QKEER-RELEASE-U{user_id}-20261012"
    visit = f"{prefix}-VISIT"
    assessment_at = (ASSESSMENT_BASE + timedelta(minutes=attempt)).isoformat()
    sampled_at = (SAMPLED_BASE + timedelta(minutes=attempt)).isoformat()
    observations = []
    values = {**LABS, "wbc": (round(float(wbc), 8), "10^9/L", "measurement")}
    for analyte, (value, unit, analyte_type) in values.items():
        observations.append({
            "id": f"{prefix}-LAB-{analyte}", "kind": "lab", "event_at": sampled_at,
            "payload": {
                "visit_id": visit, "analyte": analyte, "analyte_type": analyte_type,
                "value": value, "unit": unit, "qualifier": "=", "qc_pass": True,
                "method": "QKEER-RELEASE-SYNTHETIC", "site": "QKEER-RELEASE-TEST",
                "matrix": "blood", "report_reference": f"{prefix}-SYNTHETIC-REPORT",
            },
        })
    return {
        "schema_version": "app-bioage-1.0",
        "app_user_id": app_user_key(user_id, secret),
        "data_kind": "synthetic",
        "idempotency_key": f"{prefix}-V3",
        "assessment_at": assessment_at,
        "window_days": 28,
        "profile": {"dob": spec["dob"], "timezone": "Asia/Shanghai", "sex": "female", "menopause_stage": "unknown"},
        "consent": {
            "reference": f"{consent_prefix}-CONSENT", "version": "release-test-v1", "accepted_at": CONSENT_AT,
            "history_from": HISTORY_FROM,
            "purposes": ["age_calculation", "age_result_return", "data_storage"],
        },
        "bio_consent": {
            "reference": f"{consent_prefix}-BIO-CONSENT", "version": "release-test-v1", "accepted_at": CONSENT_AT,
            "history_from": HISTORY_FROM,
            "purposes": ["biological_age_calculation", "health_guidance", "pdf_result_return"],
        },
        "observations": observations,
    }


class Client:
    def __init__(self) -> None:
        self.base = required_env("BIOAGE_BASE_URL").rstrip("/")
        username = required_env("BIOAGE_BASIC_USERNAME")
        password = required_env("BIOAGE_BASIC_PASSWORD")
        self.secret = required_env("BIOAGE_USER_HASH_SECRET")
        self.auth = base64.b64encode(f"{username}:{password}".encode()).decode()

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            f"{self.base}{BASE_PATH}{path}", data=body, method=method,
            headers={"Authorization": f"Basic {self.auth}", "Accept": "application/json", **({"Content-Type": "application/json"} if body else {})},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"BioAge HTTP {exc.code}: {detail}") from exc
        return json.loads(raw) if raw else {}

    def seed_candidate(self, user_id: int, attempt: int, wbc: float) -> dict[str, Any]:
        return self.request(
            "POST", "/assessments",
            payload_for(user_id, self.secret, attempt=attempt, wbc=wbc),
        )

    def seed(self, user_id: int) -> dict[str, Any]:
        """Calibrate the synthetic fixture against the deployed algorithm.

        WBC is monotonic in the published method. Each candidate is a distinct
        idempotent synthetic snapshot; the successful candidate has the latest
        assessment time and becomes the user's latest synthetic report.
        """
        target = float(USERS[user_id]["target"])
        low, high = 1.0, 15.0
        best: tuple[float, float, dict[str, Any]] | None = None
        for attempt in range(1, 13):
            wbc = (low + high) / 2.0
            result = self.seed_candidate(user_id, attempt, wbc)
            value = (result.get("biological_age") or {}).get("value")
            if value is None:
                raise RuntimeError(f"user_id={user_id} 校准候选无可用结果; wbc={wbc}")
            value = float(value)
            error = abs(value - target)
            if best is None or error < best[0]:
                best = (error, wbc, result)
            print(f"CAL user_id={user_id} attempt={attempt} wbc={wbc:.6f} biological_age={value:.6f}")
            if round(value, 1) == target:
                return result
            if value < target:
                low = wbc
            else:
                high = wbc
        assert best is not None
        # Make the best candidate the newest snapshot before validation.
        return self.seed_candidate(user_id, 13, best[1])

    def latest(self, user_id: int) -> dict[str, Any]:
        key = urllib.parse.quote(app_user_key(user_id, self.secret), safe="")
        return self.request("GET", f"/users/{key}/latest?data_kind=synthetic")

    def delete(self, user_id: int) -> dict[str, Any]:
        key = urllib.parse.quote(app_user_key(user_id, self.secret), safe="")
        return self.request("DELETE", f"/users/{key}/data?data_kind=synthetic")


def validate(user_id: int, result: dict[str, Any], secret: str) -> None:
    expected = USERS[user_id]["target"]
    bio = result.get("biological_age") or {}
    value = bio.get("value")
    checks = {
        "app_user_id": result.get("app_user_id") == app_user_key(user_id, secret),
        "data_kind": result.get("data_kind") == "synthetic",
        "status": bio.get("status") == "available",
        "method": bio.get("method") == "clinical_blood_phenoage",
        "result": value is not None and round(float(value), 1) == expected,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError(f"user_id={user_id} 校验失败: {', '.join(failed)}; value={value!r}")
    print(f"OK user_id={user_id} synthetic biological_age={float(value):.1f} assessment_id={result.get('assessment_id')}")


def main() -> int:
    parser = argparse.ArgumentParser(description="QKeer BioAge release-test data loader")
    parser.add_argument("command", choices=("dry-run", "seed", "verify", "rollback"))
    parser.add_argument("--confirm", default="", help="rollback requires DELETE-SYNTHETIC-USERS-4-6")
    args = parser.parse_args()

    if args.command == "dry-run":
        secret = required_env("BIOAGE_USER_HASH_SECRET")
        for user_id, spec in USERS.items():
            print(
                f"user_id={user_id} target={spec['target']:.1f} "
                f"calibration=authoritative-service app_user_id={app_user_key(user_id, secret)}"
            )
        return 0

    client = Client()
    if args.command == "rollback":
        if args.confirm != "DELETE-SYNTHETIC-USERS-4-6":
            raise RuntimeError("回滚必须显式添加 --confirm DELETE-SYNTHETIC-USERS-4-6")
        for user_id in USERS:
            client.delete(user_id)
            print(f"DELETED user_id={user_id} data_kind=synthetic")
        return 0

    for user_id in USERS:
        result = client.seed(user_id) if args.command == "seed" else client.latest(user_id)
        validate(user_id, result, client.secret)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
