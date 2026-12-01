from __future__ import annotations

import asyncio
import unittest

from app.api import app as app_api


class _Result:
    rowcount = 1


class _Database:
    def __init__(self):
        self.executed: list[tuple[str, dict | None]] = []
        self.commits = 0

    def execute(self, statement, params=None):
        self.executed.append((str(statement), params))
        return _Result()

    def commit(self):
        self.commits += 1


class _Request:
    async def json(self):
        return {
            "deviceMac": "B0:05:F0:01:07:9E",
            "realBattery": 73,
            "displayBattery": 73,
            "source": "l19-battery-received",
            "recordTime": "2026-09-24T08:00:00Z",
        }


class DeviceBatteryLogTests(unittest.TestCase):
    def test_live_battery_observation_writes_history_and_current_device_value(self):
        database = _Database()
        previous_schema_state = app_api.DEVICE_BATTERY_LOG_SCHEMA_READY
        app_api.DEVICE_BATTERY_LOG_SCHEMA_READY = True
        try:
            result = asyncio.run(
                app_api.device_battery_log_report(_Request(), {"id": 6}, database)
            )
        finally:
            app_api.DEVICE_BATTERY_LOG_SCHEMA_READY = previous_schema_state

        statements = "\n".join(statement.lower() for statement, _ in database.executed)
        self.assertIn("insert into device_battery_log", statements)
        self.assertIn("update device", statements)
        self.assertEqual(database.executed[-1][1]["real_battery"], 73)
        self.assertEqual(database.executed[-1][1]["device_mac_norm"], "b005f001079e")
        self.assertEqual(database.commits, 1)
        self.assertTrue(result["data"]["saved"])
        self.assertTrue(result["data"]["currentDeviceUpdated"])


if __name__ == "__main__":
    unittest.main()
