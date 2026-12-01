"""Run labelled local photo acceptance tests without uploading/copying photos.

Manifest: [{"name": "sample-1", "image": "absolute/path.jpg", "finger":
"left_index", "actualSize": 9}]. Labels are used only after recognize() returns.
Keep private manifests and outputs in an ignored local directory.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np
from app.services.ring_size_recognition import recognize, RING_SIZE_RECOGNITION_RELEASE


def variants(content: bytes, enabled: bool):
    yield "original", content
    if not enabled:
        return
    image = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Cannot decode sample")
    for name, changed, quality in (
        ("resize75", cv2.resize(image, None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA), 95),
        ("jpeg85", image, 85),
        ("rotate180", cv2.rotate(image, cv2.ROTATE_180), 95),
    ):
        ok, encoded = cv2.imencode(".jpg", changed, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise ValueError("Cannot encode sample variant")
        yield name, encoded.tobytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--variants", action="store_true")
    parser.add_argument("--tolerance", default=1, type=int)
    args = parser.parse_args()
    rows = []
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    if not manifest or args.tolerance < 0:
        parser.error("Non-empty samples and non-negative tolerance required")
    for sample in manifest:
        for name, content in variants(Path(sample["image"]).read_bytes(), args.variants):
            # No label, name, image path or expected size reaches inference.
            result = recognize(content, "image/jpeg", "fixture.jpg", sample["finger"])
            estimated = result.get("ringSize")
            error = abs(estimated - sample["actualSize"]) if isinstance(estimated, int) else None
            rows.append({"name": sample["name"], "variant": name,
                         "actualSize": sample["actualSize"], "estimatedSize": estimated,
                         "status": result["status"], "failureCode": result.get("failureCode"),
                         "widthMm": result.get("measuredFingerWidthMm"),
                         "error": error, "pass": result["status"] == "ok" and error is not None and error <= args.tolerance})
    report = {"release": RING_SIZE_RECOGNITION_RELEASE, "tolerance": args.tolerance,
              "passed": sum(row["pass"] for row in rows), "total": len(rows), "results": rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
