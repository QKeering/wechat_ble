import io
import unittest
from unittest.mock import Mock, patch

from fastapi import UploadFile
from app.api import app as api


class RingSizeEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def invoke(self):
        return await api.recognize_ring_size(
            file=UploadFile(filename="fixture.jpg", file=io.BytesIO(b"fixture")),
            finger="right_index", user={"id": 1}, db=Mock(),
        )

    async def test_success_reaches_recognition_and_saves_result(self):
        with patch.object(api.ring_size_recognition, "recognize", return_value={"status": "ok"}) as recognize, patch.object(api.ring_size_records, "store_record", return_value=123):
            response = await self.invoke()
        recognize.assert_called_once()
        self.assertEqual(response["data"]["referenceRecordId"], 123)
        self.assertEqual(response["data"]["status"], "ok")

    async def test_recognition_error_returns_handled_message(self):
        with patch.object(api.ring_size_recognition, "recognize", side_effect=api.ring_size_recognition.RingSizeRecognitionError("invalid fixture")), patch.object(api.ring_size_records, "store_record") as store:
            response = await self.invoke()
        store.assert_not_called()
        self.assertEqual(response["data"]["status"], "error")
        self.assertEqual(response["data"]["message"], "invalid fixture")
