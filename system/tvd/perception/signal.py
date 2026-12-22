"""Signal-state classification from an operator-drawn ROI (SDD 3.6).

HSV hue/brightness on the lit lamp; majority filter over 0.2 s; minimum dwell 0.2 s;
UNKNOWN when contrast is too low. Fallback: a signal-timing CSV for research evaluation.
"""
from __future__ import annotations

import csv
from collections import Counter, deque
from typing import Optional

import cv2
import numpy as np

from tvd.core.config import Config, DEFAULT
from tvd.core.types import Frame, SignalColor, SignalState

# OpenCV hue is 0..179. Daytime defaults; at night LEDs bloom (red looks orange, green looks
# cyan, saturation drops), so override per camera in the calibration:
#   "signal_roi": {..., "hues": {"RED": [[8, 24]], "GREEN": [[85, 115]]}, "min_sat": 10}
DEFAULT_HUES = {
    SignalColor.RED: [(0, 10), (165, 179)],
    SignalColor.AMBER: [(11, 35)],
    SignalColor.GREEN: [(40, 100)],
}


def classify_roi(roi_bgr: np.ndarray, min_contrast: float, hues: dict | None = None,
                 min_sat: int = 80) -> SignalColor:
    if roi_bgr.size == 0:
        return SignalColor.UNKNOWN
    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    if int(v.max()) - float(np.median(v)) < min_contrast:
        return SignalColor.UNKNOWN
    lit = (v >= 0.7 * int(v.max())) & (s > min_sat)
    if lit.sum() < 5:
        return SignalColor.UNKNOWN
    lit_h = h[lit]
    scores = {}
    for color, ranges in (hues or DEFAULT_HUES).items():
        scores[color] = sum(int(((lit_h >= lo) & (lit_h <= hi)).sum()) for lo, hi in ranges)
    best = max(scores, key=scores.get)
    if scores[best] < 0.5 * lit.sum():
        return SignalColor.UNKNOWN
    return best


class SignalClassifier:
    def __init__(self, roi_polygon: np.ndarray, fps_eff: float, cfg: Config = DEFAULT,
                 hues: dict | None = None, min_sat: int | None = None):
        self.roi = roi_polygon
        self.cfg = cfg
        self.hues = {SignalColor(k): [tuple(r) for r in v] for k, v in hues.items()} if hues else None
        self.min_sat = 80 if min_sat is None else min_sat
        n = max(1, int(round(cfg.signal_majority_window_s * fps_eff)))
        self.window: deque[SignalColor] = deque(maxlen=n)
        self.state: Optional[SignalColor] = None
        self.since_t = 0.0
        self.red_start_known = False
        self._pending: Optional[SignalColor] = None
        self._pending_t = 0.0

    def _crop(self, img: np.ndarray) -> np.ndarray:
        x, y, w, h = cv2.boundingRect(self.roi)
        crop = img[y:y + h, x:x + w].copy()
        mask = np.zeros(crop.shape[:2], np.uint8)
        cv2.fillPoly(mask, [self.roi - [x, y]], 255)
        crop[mask == 0] = 0
        return crop

    def update(self, frame: Frame) -> SignalState:
        raw = classify_roi(self._crop(frame.image), self.cfg.signal_min_contrast, self.hues, self.min_sat)
        self.window.append(raw)
        voted = Counter(self.window).most_common(1)[0][0]

        if self.state is None:
            self.state, self.since_t = voted, frame.t
            self.red_start_known = False  # clip may start mid-red
        elif voted != self.state:
            if self._pending != voted:
                self._pending, self._pending_t = voted, frame.t
            elif frame.t - self._pending_t >= self.cfg.signal_min_dwell_s:
                prev = self.state
                self.state, self.since_t = voted, self._pending_t
                if voted == SignalColor.RED:
                    # red start is known only if we watched the transition from a lit state
                    self.red_start_known = prev in (SignalColor.AMBER, SignalColor.GREEN)
                self._pending = None
        else:
            self._pending = None
        return SignalState(frame.idx, frame.t, self.state, self.since_t, self.red_start_known)


class TimingCsvSignal:
    """Fallback for footage where the signal head is not visible (research only).
    CSV columns: start_s,end_s,state  (state in RED/AMBER/GREEN)."""

    def __init__(self, path: str):
        with open(path) as f:
            self.rows = [(float(r["start_s"]), float(r["end_s"]), SignalColor(r["state"].upper()))
                         for r in csv.DictReader(f)]
        self.rows.sort()

    def update(self, frame: Frame) -> SignalState:
        for i, (a, b, st) in enumerate(self.rows):
            if a <= frame.t < b:
                known = st != SignalColor.RED or i > 0
                return SignalState(frame.idx, frame.t, st, a, known)
        return SignalState(frame.idx, frame.t, SignalColor.UNKNOWN, frame.t, False)
