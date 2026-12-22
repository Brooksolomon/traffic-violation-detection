"""Plate detection, rectification and recognition (SDD 3.11 stages 1-5)."""
from __future__ import annotations

from abc import ABC, abstractmethod

import cv2
import numpy as np

from tvd.core.types import PlateRead, Track

from .fusion import RawRead, fuse


class PlateRecognizer(ABC):
    @abstractmethod
    def read_one(self, plate_img: np.ndarray) -> tuple[str, list[float]]:
        """Recognise one rectified plate crop -> (text, per-char confidence)."""


class FastPlateOcrRecognizer(PlateRecognizer):
    """Baseline from SDD 2.3 (fast-plate-ocr >= 1.0). The global models read Latin plates from many
    countries; fine-tune on alpr/synth.py output plus real Ethiopian plate photos for the unified layout."""

    def __init__(self, model: str = "cct-s-v2-global-model", device: str = "cpu"):
        from fast_plate_ocr import LicensePlateRecognizer  # optional dependency

        self.m = LicensePlateRecognizer(model, device=device)
        mode = str(getattr(self.m.config, "image_color_mode", "grayscale")).lower()
        self.rgb = "rgb" in mode

    def _prep(self, img: np.ndarray) -> np.ndarray:
        if img.ndim == 2:
            return cv2.cvtColor(img, cv2.COLOR_GRAY2RGB) if self.rgb else img
        return cv2.cvtColor(img, cv2.COLOR_BGR2RGB) if self.rgb else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    def read_many(self, plate_imgs: list[np.ndarray]) -> list[tuple[str, list[float]]]:
        if not plate_imgs:
            return []
        preds = self.m.run([self._prep(p) for p in plate_imgs], return_confidence=True)
        out = []
        for p in preds:
            text = p.plate.replace("_", "")
            probs = [float(c) for c in (p.char_probs if p.char_probs is not None else [])][: len(text)]
            out.append((text, probs or [0.5] * len(text)))
        return out

    def read_one(self, plate_img):
        return self.read_many([plate_img])[0]


class PlateDetector:
    """Ultralytics model trained on plate boxes (both layouts). Weights: data/models/plate/*.pt"""

    def __init__(self, weights: str, conf: float = 0.3):
        from ultralytics import YOLO

        self.model = YOLO(weights)
        self.conf = conf

    def detect(self, vehicle_crop: np.ndarray) -> list[tuple[np.ndarray, float]]:
        r = self.model.predict(vehicle_crop, conf=self.conf, verbose=False)[0]
        out = []
        for b, s in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()):
            x1, y1, x2, y2 = b
            quad = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
            out.append((quad, float(s)))
        return out


def rectify(img: np.ndarray, quad: np.ndarray, size=(240, 80)) -> np.ndarray:
    dst = np.array([[0, 0], [size[0], 0], [size[0], size[1]], [0, size[1]]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(quad.astype(np.float32), dst)
    return cv2.warpPerspective(img, M, size)


def sharpness(img: np.ndarray) -> float:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


class VehiclePlateReader:
    """Reads the plate of one flagged vehicle from a handful of frames of its track.

    A wrong plate on a violation names the wrong owner, so a text is returned only when the plate is
    wide enough, each frame's read is confident, and several frames were read; otherwise the plate
    is reported as seen but unread, and its image is still kept for the human reviewer."""

    def __init__(self, detector: PlateDetector, recognizer: PlateRecognizer,
                 min_width_px: float = 80, grammar: bool = True, min_reads: int = 3,
                 min_char_conf: float = 0.6):
        self.det = detector
        self.rec = recognizer
        self.min_width_px = min_width_px
        self.grammar = grammar  # True = Ethiopian layout check/repair; False for foreign plates
        self.min_reads = min_reads  # fewer readable frames than this: report the plate as unread
        self.min_char_conf = min_char_conf  # a frame whose characters average below this is a guess: skip it
        self.last_crop: np.ndarray | None = None  # best plate image of the last read(), for the evidence

    def read(self, track: Track, frames: dict[int, np.ndarray]) -> PlateRead | None:
        """frames: frame_idx -> full image, for the frames around the violation."""
        reads: list[RawRead] = []
        best_score, best_idx = -1.0, None
        self.last_crop = None
        for p in track.points:
            img = frames.get(p.idx)
            if img is None:
                continue
            x1, y1, x2, y2 = map(int, p.bbox)
            crop = img[max(0, y1):y2, max(0, x1):x2]
            if crop.size == 0:
                continue
            found = self.det.detect(crop)
            if not found:
                continue
            # a neighbour's plate can fall inside the box: keep the one nearest the vehicle's centre line
            ch, cw = crop.shape[:2]
            quad, _ = min(found, key=lambda f: abs((f[0][0][0] + f[0][1][0]) / 2 - cw / 2))
            w, h = float(quad[1][0] - quad[0][0]), float(quad[2][1] - quad[1][1])
            px1, py1 = int(max(0, quad[0][0] - 0.06 * w)), int(max(0, quad[0][1] - 0.12 * h))
            px2, py2 = int(min(cw, quad[1][0] + 0.06 * w)), int(min(ch, quad[2][1] + 0.12 * h))
            plate = crop[py1:py2, px1:px2]
            if plate.size == 0:
                continue
            sh = sharpness(plate)
            if w * sh > best_score:
                best_score, best_idx, self.last_crop = w * sh, p.idx, plate.copy()
            if w < self.min_width_px:
                continue  # low resolution -> skip (reported as partial if nothing else)
            text, conf = self.rec.read_one(plate)
            text = "".join(c for c in text.upper() if c.isalnum())
            if not text or sum(conf) / max(1, len(conf)) < self.min_char_conf:
                continue  # blurred plate: the recogniser still outputs characters, but they are guesses
            reads.append(RawRead(text, conf[: len(text)] or [0.5] * len(text), p.idx, w, sh))
        # One or two reads cannot be cross-checked, and a wrong plate on a violation names the wrong
        # owner, so too few reads count as no read.
        fused = fuse(reads, grammar=self.grammar) if len(reads) >= self.min_reads else None
        if fused is None:
            return PlateRead("", "unknown", None, [], True, best_idx) if best_idx is not None else None
        if sum(r.text == fused.text for r in reads) < len(reads) / 2:
            fused.partial = True  # frames disagree with the voted text
        return fused
