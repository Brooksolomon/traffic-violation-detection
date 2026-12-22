"""Motion detector for fixed thermal or low-light cameras, where the COCO-trained detector
does not recognise vehicles. Moving blobs are found by background subtraction; a blob has no
class, so every one is reported as a generic vehicle. Use only on a fixed camera, and only for
rules that need a trajectory and not a class (wrong-way driving). Chosen per camera by
"detector": "motion" in the calibration document."""
from __future__ import annotations

import cv2
import numpy as np

from tvd.core.types import Detection, VehicleClass

from .detector import Detector


class MotionDetector(Detector):
    def __init__(self, min_area_frac: float = 0.0012, max_area_frac: float = 0.25,
                 history: int = 120, var_threshold: float = 40.0, score: float = 0.6):
        self.bg = cv2.createBackgroundSubtractorMOG2(history=history, varThreshold=var_threshold,
                                                      detectShadows=False)
        self.min_area_frac, self.max_area_frac, self.score = min_area_frac, max_area_frac, score
        self._n = 0

    @property
    def classes(self) -> list[str]:
        return [VehicleClass.PRIVATE_CAR.value]

    def detect(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        mask = self.bg.apply(frame)
        self._n += 1
        if self._n <= 5:  # the background model is not settled yet
            return []
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        k = max(5, int(round(w / 95)) | 1)  # join the parts of one vehicle
        mask = cv2.dilate(mask, np.ones((k, k), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        out = []
        for c in contours:
            x, y, bw, bh = cv2.boundingRect(c)
            area = bw * bh
            if area < self.min_area_frac * w * h or area > self.max_area_frac * w * h:
                continue  # noise, or a scene-wide change such as a cut or exposure jump
            pad = k // 2  # undo the dilation
            out.append(Detection((float(x + pad), float(y + pad), float(x + bw - pad), float(y + bh - pad)),
                                 VehicleClass.PRIVATE_CAR, self.score))
        return out
