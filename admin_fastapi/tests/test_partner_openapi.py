from __future__ import annotations

import base64
import unittest
from datetime import datetime
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.openapi_partner import router
from app.core.config import settings
from app.db.session import get_db
from app.services.partner_openapi import grant_user_access, initialize_schema, provision_partner


class PartnerOpenAPITests(unittest.TestCase):
    def setUp(self):
        self.previous = {
            "openapi_token_hash_secret": settings.openapi_token_hash_secret,
            "openapi_cursor_secret": settings.openapi_cursor_secret,
            "openapi_ringfm_allowed_fields": settings.openapi_ringfm_allowed_fields,
            "openapi_fixed_external_user_id": settings.openapi_fixed_external_user_id,
            "openapi_fixed_internal_user_id": settings.openapi_fixed_internal_user_id,
            "ringfm_bridge_secret": settings.ringfm_bridge_secret,
        }
        settings.openapi_token_hash_secret = "test-token-secret"
        settings.openapi_cursor_secret = "test-cursor-secret"
        settings.openapi_ringfm_allowed_fields = '["data.status","data.score"]'
        settings.openapi_fixed_external_user_id = "231"
        settings.openapi_fixed_internal_user_id = 231
        settings.ringfm_bridge_secret = "test-ringfm-secret"
        self.engine = create_engine(
            "sqlite://", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.Session = sessionmaker(bind=self.engine, future=True)
        self.db = self.Session()
        initialize_schema(self.db)
        self.db.execute(text("""create table health_raw (
          id integer primary key, user_id integer not null, record_time datetime not null,
          device_mac varchar(64), create_time datetime, protocol varchar(32),
          source_type varchar(64), heart_rate integer, spo2 integer, hrv integer, temperature float,
          step_count integer, stress integer, sleep_state varchar(32), motion_intensity integer
        )"""))
        recorded = datetime(2026, 10, 1, 9, 0)
        self.db.execute(text("""insert into health_raw(id,user_id,record_time,device_mac,create_time,
          protocol,source_type,heart_rate,spo2,hrv,temperature,step_count,stress,sleep_state,motion_intensity)
          values(1,231,:time,'AA:BB:CC:DD:EE:FF',:time,'l19','periodic',66,98,42,33.2,123,18,'light',2)"""), {"time": recorded})
        self.db.execute(text("""insert into health_raw(id,user_id,record_time,device_mac,create_time,
          protocol,source_type,heart_rate) values(2,231,:time,'AA:BB:CC:DD:EE:FF',:time,'l19','periodic',67)"""), {"time": datetime(2026, 10, 1, 10, 0)})
        self.db.execute(text("""create table ring_history_raw_frame (
          id integer primary key, user_id integer not null, device_mac varchar(64), protocol varchar(32),
          source_type varchar(64), raw_hex text not null, raw_byte_length integer, record_time_start datetime,
          record_time_end datetime, received_at datetime, parse_status varchar(32), parsed_record_count integer,
          first_seen_at datetime, last_seen_at datetime, create_time datetime, update_time datetime
        )"""))
        self.db.execute(text("""insert into ring_history_raw_frame(id,user_id,device_mac,protocol,source_type,raw_hex,
          raw_byte_length,record_time_start,received_at,parse_status,parsed_record_count,first_seen_at,last_seen_at,create_time,update_time)
          values(1,231,'AA:BB:CC:DD:EE:FF','l19','history','ABCD',2,:time,:time,'parsed',1,:time,:time,:time,:time)"""), {"time": recorded})
        self.db.commit()
        provision_partner(
            self.db, partner_id="partner-a", client_id="client-a", client_secret="secret-a",
            allowed_scopes=["collected_data:read", "raw_frames:read", "ringfm:read"], allowed_purposes=["contracted_health_service"],
        )
        grant_user_access(
            self.db, partner_id="partner-a", external_user_id="231", internal_user_id=231,
            scopes=["collected_data:read", "raw_frames:read", "ringfm:read"], purpose="contracted_health_service", consent_revision="v1",
        )
        self.app = FastAPI()
        self.app.include_router(router)

        def override_db():
            yield self.db

        self.app.dependency_overrides[get_db] = override_db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        for name, value in self.previous.items():
            setattr(settings, name, value)

    @staticmethod
    def _basic_header():
        encoded = base64.b64encode(b"client-a:secret-a").decode("ascii")
        return {"Authorization": f"Basic {encoded}"}

    def _token(self, scopes=None) -> str:
        response = self.client.post(
            "/openapi/v1/auth/token", headers=self._basic_header(),
            json={"scopes": scopes or ["collected_data:read", "ringfm:read"], "purpose": "contracted_health_service"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], "OK")
        return response.json()["data"]["access_token"]

    def test_token_data_pagination_and_object_authorization(self):
        token = self._token()
        headers = {"Authorization": f"Bearer {token}"}
        query = "start_time=2026-10-01T00%3A00%3A00%2B08%3A00&end_time=2026-10-02T00%3A00%3A00%2B08%3A00&limit=1"
        response = self.client.get(f"/openapi/v1/collected-data?{query}", headers=headers)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["code"], "OK")
        self.assertTrue(payload["data"]["has_more"])
        self.assertEqual(payload["data"]["items"][0]["raw_data"]["heart_rate"], 66)
        self.assertNotIn("AA:BB:CC:DD:EE:FF", response.text)
        self.assertTrue(payload["data"]["items"][0]["device_ref"].startswith("dev_"))
        bad_cursor = self.client.get(
            f"/openapi/v1/collected-data?{query}&cursor={payload['data']['next_cursor']}x", headers=headers
        )
        self.assertEqual(bad_cursor.status_code, 400)
        self.assertEqual(bad_cursor.json()["code"], "INVALID_CURSOR")
        old_user_path = self.client.get(f"/openapi/v1/users/other-user/collected-data?{query}", headers=headers)
        self.assertEqual(old_user_path.status_code, 404)
        rejected_token = self.client.post(
            "/openapi/v1/auth/token", headers=self._basic_header(),
            json={"user_id": "other-user", "scopes": ["collected_data:read"], "purpose": "contracted_health_service"},
        )
        self.assertEqual(rejected_token.status_code, 403)
        self.assertEqual(rejected_token.json()["code"], "USER_ACCESS_DENIED")

    def test_ringfm_is_allowlisted_and_does_not_expose_internal_fields(self):
        token = self._token()
        with patch("app.services.partner_openapi.request_ringfm_payload", return_value={
            "data": {"status": "insufficient_data", "score": None, "private_vector": [1, 2]},
            "internal_user_id": 231, "token": "never-expose",
        }):
            response = self.client.get(
                "/openapi/v1/ringfm/dashboard?days=30",
                headers={"Authorization": f"Bearer {token}"},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()["data"]
        self.assertEqual(body["ringfm_payload"], {"data": {"status": "insufficient_data", "score": None}})
        self.assertNotIn("private_vector", response.text)
        self.assertNotIn("never-expose", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_invalid_bearer_has_actual_401_with_challenge(self):
        response = self.client.get(
            "/openapi/v1/collected-data?start_time=2026-10-01T00%3A00%3A00%2B08%3A00&end_time=2026-10-02T00%3A00%3A00%2B08%3A00",
            headers={"Authorization": "Bearer invalid"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "INVALID_TOKEN")
        self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_raw_frames_require_the_separate_scope_and_hide_mac(self):
        token = self._token(["raw_frames:read"])
        response = self.client.get(
            "/openapi/v1/raw-frames?start_time=2026-10-01T00%3A00%3A00%2B08%3A00&end_time=2026-10-02T00%3A00%3A00%2B08%3A00",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["items"][0]["raw_hex"], "ABCD")
        self.assertNotIn("AA:BB:CC:DD:EE:FF", response.text)


if __name__ == "__main__":
    unittest.main()
