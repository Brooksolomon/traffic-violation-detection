"""Detectors (SDD 3.4, 6.2). YOLO baseline now; RF-DETR/RTMDet adapters plug in later."""
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from tvd.core.types import Detection, VehicleClass


DEFAULT_WEIGHTS = "data/models/yolo11s.pt"  # COCO-trained YOLO11-small; downloaded on first use


class Detector(ABC):
    @abstractmethod
    def detect(self, frame: np.ndarray) -> list[Detection]: ...

    @property
    @abstractmethod
    def classes(self) -> list[str]: ...


# COCO -> project taxonomy. Pretrained COCO has no minibus/Bajaj/handcart;
# those appear only after fine-tuning (use a model whose names match VehicleClass values).
COCO_MAP = {
    "car": VehicleClass.PRIVATE_CAR,
    "bus": VehicleClass.BUS,
    "truck": VehicleClass.TRUCK,
    "motorcycle": VehicleClass.MOTORCYCLE,
    "bicycle": VehicleClass.BICYCLE,
    "person": VehicleClass.PEDESTRIAN,
}


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def suppress_cross_class(dets: list[Detection], iou_threshold: float = 0.7) -> list[Detection]:
    """Class-agnostic NMS. The model's own NMS runs per class, so one vehicle can come back
    as both 'car' and 'truck' with near-identical boxes; each would then get its own track
    and its own violation. Keep only the highest-scoring box of such a group. A person and a
    vehicle never suppress each other: a rider's box legitimately overlaps the motorcycle's, and
    dropping the motorcycle would leave only a 'pedestrian' that the vehicle rules ignore."""
    kept: list[Detection] = []
    for d in sorted(dets, key=lambda x: x.score, reverse=True):
        if all(d.cls.is_vehicle != k.cls.is_vehicle or _iou(d.bbox, k.bbox) < iou_threshold for k in kept):
            kept.append(d)
    return kept


class UltralyticsDetector(Detector):
    """Any Ultralytics model (YOLOv8/11, RT-DETR). Fine-tuned models should name classes
    with VehicleClass values (e.g. 'minibus_taxi', 'bajaj'); COCO names are mapped."""

    def __init__(self, weights: str = DEFAULT_WEIGHTS, score_threshold: float = 0.25,
                 imgsz: int = 1280, device: str | None = None):
        from ultralytics import YOLO  # lazy import: heavy

        self.model = YOLO(weights)
        self.score_threshold = score_threshold
        self.imgsz = imgsz
        self.device = device
        names = self.model.names
        self._map: dict[int, VehicleClass] = {}
        for i, n in names.items():
            if n in COCO_MAP:
                self._map[i] = COCO_MAP[n]
            else:
                try:
                    self._map[i] = VehicleClass(n)
                except ValueError:
                    pass  # class not in taxonomy -> ignored

    @property
    def classes(self) -> list[str]:
        return sorted({c.value for c in self._map.values()})

    def detect(self, frame: np.ndarray) -> list[Detection]:
        r = self.model.predict(frame, conf=self.score_threshold, imgsz=self.imgsz,
                               device=self.device, verbose=False)[0]
        out: list[Detection] = []
        if r.boxes is None:
            return out
        xyxy = r.boxes.xyxy.cpu().numpy()
        conf = r.boxes.conf.cpu().numpy()
        cls = r.boxes.cls.cpu().numpy().astype(int)
        for b, s, c in zip(xyxy, conf, cls):
            vc = self._map.get(int(c))
            if vc is not None:
                out.append(Detection(tuple(map(float, b)), vc, float(s)))
        return suppress_cross_class(out)
