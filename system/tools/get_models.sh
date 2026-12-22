#!/usr/bin/env bash
# Download small runtime models into data/models/.
set -euo pipefail
mkdir -p data/models
curl -L --fail -o data/models/face_detection_yunet_2023mar.onnx \
  https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
echo "YuNet face detector saved. YOLO weights (data/models/yolo11s.pt) download automatically on first tvd-run."
