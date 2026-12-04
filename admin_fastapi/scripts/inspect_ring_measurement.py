"""Explicit local photo QA. Never invoked by the upload API.

The output masks the card interior. Keep QA pictures out of Git and remove
them after review; the source photograph is never copied by this command.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np
from app.services.local_ring_measurement import LocalMeasurementError, measure_card_calibrated_finger
from app.services.ring_size_recognition import build_local_card_measurement_result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--finger", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    content = args.image.read_bytes()
    geometry = {}
    try:
        measured = measure_card_calibrated_finger(content, args.finger, debug_geometry=geometry)
        result = build_local_card_measurement_result(measured, target_finger=args.finger, target_finger_label=args.finger)
        result["sampleWidthsMm"] = measured.sample_widths_mm
    except LocalMeasurementError as exc:
        result = {"status": "needs_retry", "reason": str(exc), "diagnostics": exc.diagnostics}
    image = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Cannot decode photo")
    card = geometry.get("card_corners_px")
    if card:
        polygon = np.rint(card).astype(np.int32)
        cv2.fillConvexPoly(image, polygon, (35, 35, 35))
        cv2.polylines(image, [polygon], True, (0, 220, 0), 5)
    edges = geometry.get("finger_edges_px")
    accepted = geometry.get("accepted_section_indexes", [])
    for index, pair in enumerate(geometry.get("section_edges_px", [])):
        start, end = np.rint(pair).astype(np.int32)
        colour = (0, 180, 255) if index in accepted else (150, 150, 150)
        cv2.line(image, tuple(start), tuple(end), colour, 2)
    if edges:
        a, b = np.rint(edges).astype(np.int32)
        cv2.line(image, tuple(a), tuple(b), (0, 0, 255), 5)
        for point in (a, b):
            cv2.circle(image, tuple(point), 9, (0, 220, 255), -1)
    label = f'{args.finger}: {result["status"]}; size={result.get("ringSize", "none")}'
    cv2.putText(image, label, (20, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".jpg", image)
    if not ok:
        raise ValueError("Cannot encode QA image")
    args.output.write_bytes(encoded.tobytes())
    print(json.dumps({"result": result, "geometry": geometry}, ensure_ascii=True))


if __name__ == "__main__":
    main()
