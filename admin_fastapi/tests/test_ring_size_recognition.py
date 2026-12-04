from __future__ import annotations

import unittest
from unittest.mock import patch

import cv2
import numpy as np

from app.services.ring_size_recognition import (
    _decode_provider_response,
    _vision_prompt,
    build_measurement_result,
    build_local_card_measurement_result,
    normalize_target_finger,
    parse_vision_measurement,
    recognize,
    validate_image,
    recognition_runtime_details,
)
from app.services.local_ring_measurement import (
    CARD_HEIGHT_MM,
    CARD_WIDTH_MM,
    LocalFingerMeasurement,
    LocalMeasurementError,
    _orient_card_corners_to_long_edge,
    _validate_card_perspective,
)


class RingSizeRecognitionTests(unittest.TestCase):
    @patch("app.services.ring_size_recognition.measure_card_calibrated_finger")
    def test_new_conversion_never_runs_with_an_old_measurement_module(self, measure):
        with patch("app.services.ring_size_recognition.local_ring_measurement.LOCAL_MEASUREMENT_RELEASE", "legacy"):
            result = recognize(b"\xff\xd8\xff\xe0", "image/jpeg", "fixture.jpg", "left_index")
        measure.assert_not_called()
        self.assertEqual(result['failureCode'], 'algorithm_version_mismatch')
        self.assertNotIn('ringSize', result)
        self.assertEqual(result['measurementRelease'], 'legacy')

    def test_runtime_details_identify_both_loaded_modules_without_paths(self):
        details = recognition_runtime_details()
        self.assertEqual(details['recognitionRelease'], 'ring-size-20261028.3')
        self.assertEqual(details['measurementRelease'], 'ring-outline-20261028.3')
        self.assertRegex(details['recognitionFingerprint'], r'^[0-9a-f]{12}$')
        self.assertRegex(details['measurementFingerprint'], r'^[0-9a-f]{12}$')
        self.assertNotIn('path', str(details).lower())

    def test_local_out_of_chart_never_clamps_to_smallest_or_largest_size(self):
        for width in (15.0, 26.0):
            measured = LocalFingerMeasurement('left', 'index', (), 120.0, width)
            result = build_local_card_measurement_result(measured, target_finger='left_index', target_finger_label='左手食指')
            self.assertEqual(result['status'], 'needs_retry')
            self.assertEqual(result['failureCode'], 'size_out_of_range')
            self.assertNotIn('ringSize', result)

    def test_half_step_coverage_accepts_nearest_smallest_size_but_not_arbitrary_clamping(self):
        measured = LocalFingerMeasurement('left', 'index', (), 120.0, 18.3)
        result = build_local_card_measurement_result(measured, target_finger='left_index', target_finger_label='左手食指')
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['ringSize'], 6)
        measured = LocalFingerMeasurement('left', 'index', (), 120.0, 17.0)
        result = build_local_card_measurement_result(measured, target_finger='left_index', target_finger_label='左手食指')
        self.assertEqual(result['status'], 'needs_retry')

    def test_vertical_card_maps_its_physical_long_edge_to_85_point_6_mm(self):
        # A card may be placed vertically in a portrait photo.  Its top image
        # edge is then the 53.98 mm short edge, not the 85.6 mm calibration
        # edge.  The transform must retain the physical dimensions.
        vertical_card = np.array(
            [[100, 50], [120, 50], [120, 250], [100, 250]],
            dtype=np.float32,
        )

        oriented = _orient_card_corners_to_long_edge(vertical_card)
        transform = cv2.getPerspectiveTransform(
            oriented,
            np.array(
                [[0, 0], [CARD_WIDTH_MM, 0], [CARD_WIDTH_MM, CARD_HEIGHT_MM], [0, CARD_HEIGHT_MM]],
                dtype=np.float32,
            ),
        )
        mapped = cv2.perspectiveTransform(np.array([oriented], dtype=np.float32), transform)[0]

        self.assertAlmostEqual(float(np.linalg.norm(mapped[1] - mapped[0])), CARD_WIDTH_MM, places=3)
        self.assertAlmostEqual(float(np.linalg.norm(mapped[3] - mapped[0])), CARD_HEIGHT_MM, places=3)

    def test_vertical_card_perspective_checks_its_long_edges(self):
        # The two vertical sides are the long physical edges.  A 6% mismatch
        # must fail even though the short top/bottom sides are identical.
        card = np.array([[100, 50], [120, 50], [120, 156], [100, 150]], dtype=np.float32)

        with self.assertRaisesRegex(LocalMeasurementError, "透视角度"):
            _validate_card_perspective(card)

    def test_provider_response_accepts_sse_payload(self):
        response = _decode_provider_response('event: message\ndata: {"choices":[{"message":{"content":"{}"}}]}\n\ndata: [DONE]\n')

        self.assertIn("choices", response)

    def test_provider_response_combines_sse_text_deltas(self):
        response = _decode_provider_response(
            'data: {"choices":[{"delta":{"content":"{\\\"usable\\\":"}}]}\n'
            'data: {"choices":[{"delta":{"content":"true}"}}]}\n'
            'data: [DONE]\n'
        )

        self.assertEqual(response["choices"][0]["message"]["content"], '{"usable":true}')

    def test_automatic_ruler_measurement_returns_nearest_ring_size(self):
        measurement = parse_vision_measurement({
            "usable": True,
            "referenceKind": "ruler",
            "referenceLengthPx": 500,
            "fingerWidthPx": 187,
            "knuckleWidthPx": 193,
            "fingerWidthSource": "skin",
            "referenceConfidence": 0.98,
            "fingerConfidence": 0.96,
            "knuckleConfidence": 0.97,
            "perspectiveScore": 0.95,
            "imageQualityScore": 0.97,
            "angleDifferenceDegrees": 2,
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="left_index",
            target_finger_label="左手食指",
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["ringSize"], 9)
        self.assertEqual(result["measuredFingerDiameterMm"], 18.9)
        self.assertEqual(result["measuredFingerWidthMm"], 19.3)
        self.assertEqual(result["referenceKind"], "ruler")
        self.assertEqual(result["targetFingerLabel"], "左手食指")
        self.assertEqual(result["calculationVersion"], "knuckle-v2")

    def test_ambiguous_photo_is_rejected_for_recapture(self):
        measurement = parse_vision_measurement({
            "usable": False,
            "reason": "模型内部字段 fingerWidthPx 无法定位",
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="right_ring",
            target_finger_label="右手无名指",
        )

        self.assertEqual(result["status"], "needs_retry")
        self.assertIn("稳定定位", result["message"])
        self.assertNotIn("fingerWidthPx", result["message"])

    def test_unworn_finger_is_explicitly_supported_by_the_measurement_prompt(self):
        prompt = _vision_prompt("左手食指")

        self.assertIn("未佩戴戒指是标准拍法", prompt)
        self.assertIn("不能因为照片中没有戒指", prompt)

    def test_invalid_image_magic_bytes_are_not_sent_to_provider(self):
        with self.assertRaisesRegex(Exception, "格式无效"):
            validate_image(b"not a jpeg", "image/jpeg", "photo.jpg")

    def test_target_finger_requires_a_specific_hand_and_finger(self):
        self.assertEqual(normalize_target_finger("left_index"), ("left_index", "左手食指"))
        with self.assertRaisesRegex(Exception, "选择待测"):
            normalize_target_finger("index")

    def test_ring_outer_edge_is_rejected_instead_of_returning_a_larger_size(self):
        measurement = parse_vision_measurement({
            "usable": True,
            "referenceKind": "card",
            "referenceLengthPx": 500,
            "fingerWidthPx": 100,
            "knuckleWidthPx": 100,
            "fingerWidthSource": "ring_outer",
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="left_index",
            target_finger_label="左手食指",
        )

        self.assertEqual(result["status"], "needs_retry")
        self.assertIn("戒指外圈", result["message"])

    def test_wider_knuckle_controls_the_recommended_ring_size(self):
        measurement = parse_vision_measurement({
            "usable": True,
            "referenceKind": "ruler",
            "referenceLengthPx": 500,
            "fingerWidthPx": 185,
            "knuckleWidthPx": 193,
            "fingerWidthSource": "skin",
            "referenceConfidence": 0.98,
            "fingerConfidence": 0.96,
            "knuckleConfidence": 0.96,
            "perspectiveScore": 0.96,
            "imageQualityScore": 0.96,
            "angleDifferenceDegrees": 1,
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="left_index",
            target_finger_label="左手食指",
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["ringSize"], 9)
        self.assertEqual(result["wearingPositionDiameterMm"], 18.5)
        self.assertEqual(result["knuckleDiameterMm"], 19.3)

    def test_implausibly_wide_knuckle_is_rejected_instead_of_returning_oversized_ring(self):
        measurement = parse_vision_measurement({
            "usable": True,
            "referenceKind": "card",
            "referenceLengthPx": 428,
            "fingerWidthPx": 82.5,
            "knuckleWidthPx": 110,
            "fingerWidthSource": "skin",
            "referenceConfidence": 0.95,
            "fingerConfidence": 0.9,
            "knuckleConfidence": 0.9,
            "perspectiveScore": 0.9,
            "imageQualityScore": 0.9,
            "angleDifferenceDegrees": 3,
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="left_index",
            target_finger_label="左手食指",
        )

        self.assertEqual(result["status"], "needs_retry")
        self.assertIn("相差过大", result["message"])

    def test_medium_quality_or_nonparallel_photo_returns_a_warning(self):
        measurement = parse_vision_measurement({
            "usable": True,
            "referenceKind": "ruler",
            "referenceLengthPx": 500,
            "fingerWidthPx": 150,
            "knuckleWidthPx": 155,
            "fingerWidthSource": "skin",
            "referenceConfidence": 0.84,
            "fingerConfidence": 0.84,
            "knuckleConfidence": 0.84,
            "perspectiveScore": 0.84,
            "imageQualityScore": 0.84,
            "angleDifferenceDegrees": 7,
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="left_index",
            target_finger_label="左手食指",
        )

        self.assertEqual(result["status"], "ok")
        self.assertTrue(any("质量一般" in warning for warning in result["warnings"]))
        self.assertTrue(any("拍摄角度" in warning for warning in result["warnings"]))

    def test_low_quality_photo_is_rejected(self):
        measurement = parse_vision_measurement({
            "usable": True,
            "referenceKind": "ruler",
            "referenceLengthPx": 500,
            "fingerWidthPx": 150,
            "knuckleWidthPx": 155,
            "fingerWidthSource": "skin",
            "referenceConfidence": 0.6,
            "fingerConfidence": 0.6,
            "knuckleConfidence": 0.6,
            "perspectiveScore": 0.6,
            "imageQualityScore": 0.6,
            "angleDifferenceDegrees": 1,
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="left_index",
            target_finger_label="左手食指",
        )

        self.assertEqual(result["status"], "needs_retry")
        self.assertIn("过暗、模糊", result["message"])

    def test_plane_mismatch_gets_a_neutral_location_instruction(self):
        measurement = parse_vision_measurement({
            "usable": False,
            "reason": "手指和标准卡片不在同一平面",
        })

        result = build_measurement_result(
            measurement,
            provider="test",
            model="vision-test",
            target_finger="left_index",
            target_finger_label="左手食指",
        )

        self.assertEqual(result["status"], "needs_retry")
        self.assertIn("定位待测手指和标准卡片", result["message"])

    @patch("app.services.ring_size_recognition._provider_response")
    @patch("app.services.ring_size_recognition.measure_card_calibrated_finger")
    def test_local_card_measurement_uses_shared_outline_calibration(self, local_measurement, provider_response):
        local_measurement.return_value = LocalFingerMeasurement(
            hand="left",
            finger="index",
            card_corners_px=((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)),
            pip_width_px=119.0,
            pip_width_mm=19.3,
        )

        result = recognize(b"\xff\xd8\xff\xe0", "image/jpeg", "photo.jpg", "left_index")

        provider_response.assert_not_called()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["ringSize"], 7)
        self.assertEqual(result["innerDiameterMm"], 17.3)
        self.assertEqual(result["fittingConversionRatio"], 0.90)
        self.assertEqual(result["calculationVersion"], "local-card-v3")
        self.assertTrue(result["requiresTryOn"])
        self.assertNotIn("wearingPositionDiameterMm", result)

    @patch("app.services.ring_size_recognition._provider_response")
    @patch("app.services.ring_size_recognition.measure_card_calibrated_finger")
    def test_local_failure_does_not_send_a_photo_to_the_provider(self, local_measurement, provider_response):
        local_measurement.side_effect = LocalMeasurementError("card missing")

        result = recognize(b"\xff\xd8\xff\xe0", "image/jpeg", "photo.jpg", "left_index")

        provider_response.assert_not_called()
        self.assertEqual(result["status"], "needs_retry")
        self.assertEqual(result["failureCode"], "measurement_unavailable")

    @patch("app.services.ring_size_recognition.measure_card_calibrated_finger")
    def test_local_card_failure_has_an_actionable_safe_category(self, local_measurement):
        local_measurement.side_effect = LocalMeasurementError("未能识别到完整的标准卡片长边。")

        result = recognize(b"\xff\xd8\xff\xe0", "image/jpeg", "photo.jpg", "left_index")

        self.assertEqual(result["status"], "needs_retry")
        self.assertEqual(result["failureCode"], "card_not_found")
        self.assertIn("四个角", result["message"])

    @patch("app.services.ring_size_recognition.measure_card_calibrated_finger")
    def test_local_failure_preserves_safe_measurement_diagnostics_for_server_logs(self, local_measurement):
        local_measurement.side_effect = LocalMeasurementError(
            "本地测得的手指宽度超出可信范围。",
            diagnostics={"measured_width_mm": 31.2, "finger_width_px": 102.3},
        )

        result = recognize(b"\xff\xd8\xff\xe0", "image/jpeg", "photo.jpg", "left_index")

        self.assertEqual(result["failureCode"], "measurement_out_of_range")
        self.assertEqual(result["failureDetails"]["measured_width_mm"], 31.2)


if __name__ == "__main__":
    unittest.main()
