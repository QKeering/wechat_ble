#!/usr/bin/env bash
# Install the runtime needed by the local hand/card recognizer on Linux.
# MediaPipe declares JAX as a package dependency, but hand landmarks do not
# use it.  On older CentOS hosts pip may try to build ml_dtypes for JAX and
# fail.  Install the required runtime wheels first, then MediaPipe itself
# without the unused JAX dependency tree.
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python}"

"${PYTHON_BIN}" -m pip install --upgrade \
  "numpy<2" \
  "protobuf>=4.25.3,<5" \
  "absl-py" \
  "attrs>=19.1.0" \
  "flatbuffers>=2.0" \
  "contourpy==1.1.1" \
  "matplotlib==3.7.5" \
  "opencv-python-headless==4.11.0.86"
"${PYTHON_BIN}" -m pip install --no-deps "mediapipe==0.10.18"

"${PYTHON_BIN}" -c "import cv2, mediapipe; from app.services.local_ring_measurement import MODEL_PATH; print('mediapipe=', mediapipe.__version__, 'model=', MODEL_PATH, 'exists=', MODEL_PATH.is_file())"
