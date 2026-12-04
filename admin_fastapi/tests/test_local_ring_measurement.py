from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from app.services.local_ring_measurement import (
    LocalMeasurementError,
    _find_card_corners,
    _measurement_scene_roi,
    _skin_edge_pair,
    _validate_card_perspective,
    _validate_uncluttered_scene,
    measure_card_calibrated_finger,
    _card_scaled_edge_pair,
    _consistent_sections,
    _hand_landmarks,
)


class LocalRingMeasurementTests(unittest.TestCase):
    def run_pipeline(self, widths):
        image = np.full((1000, 1000, 3), 245, dtype=np.uint8)
        encoded = cv2.imencode('.jpg', image)[1].tobytes()
        landmarks = [SimpleNamespace(x=0.3, y=0.3) for _ in range(21)]
        landmarks[5] = SimpleNamespace(x=0.3, y=0.4)
        card = np.array([[500, 500], [928, 500], [928, 769.9], [500, 769.9]], np.float32)
        calls = []
        def find(*args, **kwargs):
            calls.append('card')
            return card
        def edges(*args):
            calls.append('finger')
            value = next(widths)
            return np.array([250, 300], np.float32), np.array([250 + value, 300], np.float32)
        with patch('app.services.local_ring_measurement._hand_landmarks', return_value=landmarks), patch('app.services.local_ring_measurement._find_card_corners', side_effect=find), patch('app.services.local_ring_measurement._measurement_scene_bounds', return_value=(0, 0, 1000, 1000)), patch('app.services.local_ring_measurement._card_scaled_edge_pair', side_effect=edges):
            result = measure_card_calibrated_finger(encoded, 'left_index')
        return result, calls

    def test_card_is_located_before_any_finger_width_and_stable_sections_pass(self):
        result, calls = self.run_pipeline(iter([95, 94, 96, 125, 95]))
        self.assertEqual(calls[0], 'card')
        self.assertAlmostEqual(result.pip_width_mm, 19.0, places=1)
        self.assertEqual(len(result.sample_widths_mm), 5)
        self.assertEqual(len(result.finger_edges_px), 2)

    def test_shadow_sensitive_sections_do_not_return_a_size(self):
        with self.assertRaisesRegex(LocalMeasurementError, '测量不稳定'):
            self.run_pipeline(iter([95, 110, 80, 130, 60]))

    def test_skin_outline_wins_over_a_stronger_desk_shadow(self):
        lab = np.full((400, 400, 3), (220, 128, 128), np.uint8)
        lab[:, 80:321] = (70, 128, 128)  # broad desk shadow
        lab[:, 100:301] = (150, 145, 140)  # actual skin
        lab[:, 145:150, 0] = 80  # a crease has no foreground chroma change
        a, b = _card_scaled_edge_pair(lab, np.array([200, 160], np.float32), np.array([200, 240], np.float32), 0.1)
        self.assertAlmostEqual(float(np.linalg.norm(a - b)), 200, delta=8)

    def test_consensus_discards_one_shadow_outlier_without_hiding_failed_majority(self):
        indexes = _consistent_sections([19.1, 19.3, 25.0, 19.2, 19.4])
        self.assertEqual(set(indexes), {0, 1, 3, 4})
        with self.assertRaises(LocalMeasurementError):
            _consistent_sections([19.0, 19.1, 22.0, 22.1, 14.0])

    def test_consensus_accepts_a_naturally_tapered_knuckle(self):
        widths = [17.05, 17.51, 18.44, 19.06, 19.53]
        indexes = _consistent_sections(widths, [-2.8, -1.4, 0, 1.4, 2.8])
        self.assertEqual(indexes, [0, 1, 2, 3, 4])

    def test_canonical_landmarks_map_back_to_the_original_pixel_coordinates(self):
        image = np.full((400, 600, 3), 245, np.uint8)
        first = [SimpleNamespace(x=0.2, y=0.5) for _ in range(21)]
        first[9] = SimpleNamespace(x=0.8, y=0.5)  # fingers point right
        canonical = [SimpleNamespace(x=0.25, y=0.25) for _ in range(21)]
        with patch('app.services.local_ring_measurement._detect_hand_landmarks', side_effect=[first, canonical]) as detect:
            mapped = _hand_landmarks(image, 'left')
        self.assertEqual(detect.call_args_list[1].args[0].shape[:2], (600, 400))
        self.assertAlmostEqual(mapped[6].x * 600, 449)
        self.assertAlmostEqual(mapped[6].y * 400, 100)

    def test_scene_validation_uses_only_the_hand_and_card_region(self):
        image = np.full((1_000, 1_000, 3), 245, dtype=np.uint8)
        # This simulates an unrelated keyboard/monitor at the top of a photo.
        cv2.rectangle(image, (0, 0), (999, 280), (30, 30, 30), thickness=-1)
        landmarks = [SimpleNamespace(x=x, y=y) for x, y in ((0.18, 0.42), (0.38, 0.72), (0.25, 0.62))]
        card_corners = np.array([[480, 510], [800, 510], [800, 712], [480, 712]], dtype=np.float32)

        roi = _measurement_scene_roi(image, landmarks, card_corners)

        self.assertLess(float((cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) < 65).mean()), 0.01)
        _validate_uncluttered_scene(roi)

    def test_lighter_card_is_found_when_dark_background_touches_photo_edge(self):
        """Auto exposure may lift a black card above the strict dark threshold."""
        image = np.full((1_000, 800, 3), 245, dtype=np.uint8)
        # A keyboard-like dark region must not become the reference because it
        # is joined to the photo boundary.
        cv2.rectangle(image, (0, 0), (799, 240), (35, 35, 35), thickness=-1)
        # A compressed/brightened card body which the strict <=100 pass misses.
        cv2.rectangle(image, (360, 520), (660, 710), (145, 145, 145), thickness=-1)

        corners = _find_card_corners(image)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 510, delta=20)
        self.assertAlmostEqual(center[1], 615, delta=20)

    def test_high_resolution_card_with_a_bright_label_uses_merged_fallback(self):
        image = np.full((2_048, 3_072, 3), 245, dtype=np.uint8)
        cv2.rectangle(image, (1_700, 1_050), (2_540, 1_580), (85, 85, 85), thickness=-1)
        # A large reflective label splits the black body beyond the regular
        # 31px closing kernel used by the strict detector.  The two fragments
        # are deliberately much wider than a card, so neither is valid alone.
        cv2.rectangle(image, (1_700, 1_290), (2_540, 1_330), (230, 230, 230), thickness=-1)

        corners = _find_card_corners(image)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 2_120, delta=25)
        self.assertAlmostEqual(center[1], 1_315, delta=25)

    def test_card_outline_fallback_handles_a_light_card_body(self):
        image = np.full((1_200, 1_600, 3), 245, dtype=np.uint8)
        cv2.rectangle(image, (540, 580), (1_080, 920), (205, 205, 205), thickness=-1)
        cv2.rectangle(image, (540, 580), (1_080, 920), (25, 25, 25), thickness=5)

        corners = _find_card_corners(image)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 810, delta=25)
        self.assertAlmostEqual(center[1], 750, delta=25)

    def test_card_label_is_rejected_when_it_is_too_small_for_the_selected_finger(self):
        image = np.full((2_000, 2_000, 3), 245, dtype=np.uint8)
        # A dark printed label can look more card-like than an overexposed
        # card body in a threshold pass.  It is far too short to calibrate a
        # 200px-wide finger and must not win over the full card.
        cv2.rectangle(image, (80, 1_260), (310, 1_405), (40, 40, 40), thickness=-1)
        cv2.rectangle(image, (960, 1_000), (1_780, 1_515), (145, 145, 145), thickness=-1)

        corners = _find_card_corners(image, min_card_long_side_px=700)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 1_370, delta=25)
        self.assertAlmostEqual(center[1], 1_258, delta=25)

    def test_yellow_card_body_is_merged_across_a_dark_magnetic_stripe(self):
        image = np.full((1_600, 1_600, 3), 245, dtype=np.uint8)
        yellow = cv2.cvtColor(np.uint8([[[28, 170, 225]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
        cv2.rectangle(image, (720, 720), (1_300, 1_085), yellow, thickness=-1)
        cv2.rectangle(image, (720, 805), (1_300, 885), (35, 35, 35), thickness=-1)
        cv2.rectangle(image, (780, 915), (1_200, 980), (245, 245, 245), thickness=-1)

        corners = _find_card_corners(image, min_card_long_side_px=500)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 1_010, delta=25)
        self.assertAlmostEqual(center[1], 903, delta=25)

    def test_light_card_with_a_dark_magnetic_stripe_is_found(self):
        # A white/silver payment card on a coloured surface cannot satisfy a
        # dark-card threshold.  The light-card pass should use the full
        # low-saturation body and its magnetic stripe together.
        image = np.full((1_600, 1_600, 3), (80, 95, 0), dtype=np.uint8)
        cv2.rectangle(image, (720, 320), (1_085, 900), (225, 225, 225), thickness=-1)
        cv2.rectangle(image, (820, 320), (945, 900), (35, 35, 35), thickness=-1)

        corners = _find_card_corners(image, min_card_long_side_px=500)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 903, delta=25)
        self.assertAlmostEqual(center[1], 610, delta=25)

    def test_cool_coloured_card_is_found_on_a_warm_surface(self):
        # Green/cyan debit cards are high-saturation cards, so neither the
        # black, neutral, nor yellow passes can identify their full outline.
        image = np.full((1_600, 1_600, 3), (80, 110, 180), dtype=np.uint8)
        green = cv2.cvtColor(np.uint8([[[65, 210, 210]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
        cyan = cv2.cvtColor(np.uint8([[[95, 210, 210]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
        cv2.rectangle(image, (720, 620), (1_300, 985), green, thickness=-1)
        cv2.rectangle(image, (1_010, 620), (1_300, 985), cyan, thickness=-1)

        corners = _find_card_corners(image, min_card_long_side_px=500)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 1_010, delta=25)
        self.assertAlmostEqual(center[1], 803, delta=25)

    def test_auto_cropped_scene_allows_the_valid_card_to_occupy_more_area(self):
        # A tightly cropped hand-and-card region makes the valid reference
        # card larger than the conservative full-photo 12% ceiling.
        image = np.full((420, 640, 3), 245, dtype=np.uint8)
        cv2.rectangle(image, (150, 100), (560, 360), (80, 80, 80), thickness=-1)

        corners = _find_card_corners(image, max_card_area_ratio=0.45)
        center = corners.mean(axis=0)

        self.assertAlmostEqual(center[0], 355, delta=20)
        self.assertAlmostEqual(center[1], 230, delta=20)

    def test_skin_edge_fallback_adapts_to_local_finger_chroma(self):
        image = np.full((320, 320, 3), 245, dtype=np.uint8)
        # A warm skin shade outside the primary fixed YCrCb gate.
        cv2.rectangle(image, (110, 40), (210, 280), (70, 105, 195), thickness=-1)

        edge_a, edge_b = _skin_edge_pair(
            image,
            np.array([160, 130], dtype=np.float32),
            np.array([160, 205], dtype=np.float32),
        )

        self.assertAlmostEqual(float(np.linalg.norm(edge_b - edge_a)), 100, delta=8)

    def test_outline_fallback_finds_edges_when_background_matches_skin_chroma(self):
        # Work in YCrCb so the background has exactly the same chroma as the
        # finger.  It defeats chroma-only segmentation while retaining the
        # mild luminance transition visible at a hand outline.
        ycrcb = np.full((420, 420, 3), (150, 176, 95), dtype=np.uint8)
        # This low-chroma-contrast background is deliberately close enough
        # to the finger to make the adaptive chroma mask span the whole scan.
        # The modest luminance transition at the outline remains measurable.
        cv2.rectangle(ycrcb, (135, 40), (285, 380), (130, 176, 95), thickness=-1)
        image = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)

        edge_a, edge_b = _skin_edge_pair(
            image,
            np.array([210, 150], dtype=np.float32),
            np.array([210, 260], dtype=np.float32),
        )

        self.assertAlmostEqual(float(np.linalg.norm(edge_b - edge_a)), 150, delta=10)

    def test_scene_with_a_large_dark_top_object_is_rejected(self):
        image = np.full((1_000, 800, 3), 245, dtype=np.uint8)
        cv2.rectangle(image, (0, 0), (799, 300), (35, 35, 35), thickness=-1)

        with self.assertRaisesRegex(LocalMeasurementError, "大面积深色杂物"):
            _validate_uncluttered_scene(image)

    def test_nearly_top_down_card_is_accepted_but_large_perspective_is_rejected(self):
        _validate_card_perspective(
            np.array([[100, 100], [500, 100], [500, 350], [100, 350]], dtype=np.float32)
        )

        with self.assertRaisesRegex(LocalMeasurementError, "透视角度过大"):
            _validate_card_perspective(
                np.array([[100, 100], [500, 100], [540, 350], [60, 350]], dtype=np.float32)
            )


if __name__ == "__main__":
    unittest.main()
