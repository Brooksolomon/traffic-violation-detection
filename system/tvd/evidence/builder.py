"""Evidence package (SDD 3.12, FR-050 to FR-053): clip, annotated stills, face blur, SHA-256.

Offline files only for now: clips are cut by seeking the source with ffmpeg.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np

from tvd.calibration.model import CalibrationModel
from tvd.core.types import Candidate, Track, ViolationType

log = logging.getLogger(__name__)

WINDOWS = {  # seconds before / after the event (SDD 3.12)
    ViolationType.RED_LIGHT: (5, 5),
    ViolationType.ILLEGAL_TURN: (5, 5),
    ViolationType.SPEEDING_SCREENING: (3, 3),
    ViolationType.ILLEGAL_STOP: (3, 3),
}
MAX_CLIP_S = 60


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class FaceBlurrer:
    """OpenCV YuNet face detector if available (download face_detection_yunet_2023mar.onnx
    into data/models/), else a Haar cascade fallback. Faces are blurred, never stored."""

    def __init__(self, yunet_path: str = "data/models/face_detection_yunet_2023mar.onnx"):
        self.yunet = None
        self.haar = None
        if Path(yunet_path).exists() and hasattr(cv2, "FaceDetectorYN"):
            self.yunet = cv2.FaceDetectorYN.create(yunet_path, "", (320, 320), 0.6)
        elif hasattr(cv2, "CascadeClassifier"):  # removed in OpenCV 5
            self.haar = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        else:
            log.error("NO FACE DETECTOR: run tools/get_models.sh; evidence will NOT be face-blurred (FR-053)")

    def faces(self, img: np.ndarray) -> list[tuple[int, int, int, int]]:
        if self.yunet is not None:
            h, w = img.shape[:2]
            self.yunet.setInputSize((w, h))
            _, f = self.yunet.detect(img)
            return [tuple(map(int, r[:4])) for r in f] if f is not None else []
        if self.haar is not None:
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            return [tuple(r) for r in self.haar.detectMultiScale(g, 1.1, 4, minSize=(12, 12))]
        return []

    def __call__(self, img: np.ndarray) -> np.ndarray:
        out = img.copy()
        for x, y, w, h in self.faces(img):
            x, y = max(0, x), max(0, y)
            roi = out[y:y + h, x:x + w]
            if roi.size:
                k = max(15, (w // 2) | 1)
                out[y:y + h, x:x + w] = cv2.GaussianBlur(roi, (k, k), 0)
        return out


def _draw_geometry(img, cal: CalibrationModel, c: Candidate):
    for s in cal.stop_lines:
        cv2.line(img, tuple(map(int, s.pts[0])), tuple(map(int, s.pts[1])), (0, 0, 255), 3)
    zones = []
    if c.type == ViolationType.ILLEGAL_TURN:
        zones = [(z, (255, 200, 0)) for z in cal.entry_zones] + [(z, (0, 200, 255)) for z in cal.exit_zones]
    elif c.type == ViolationType.ILLEGAL_STOP:
        zones = [(z, (0, 0, 255)) for z in cal.restricted]
    elif c.type == ViolationType.SPEEDING_SCREENING and cal.speed_zone:
        zones = [(cal.speed_zone, (255, 0, 255))]
    for z, col in zones:
        pts = np.array(z.polygon.exterior.coords, dtype=np.int32)
        cv2.polylines(img, [pts], True, col, 2)


def annotate(img, cal: CalibrationModel, c: Candidate, track: Track, frame_idx: int,
             signal: str | None, camera_id: str, t: float) -> np.ndarray:
    out = img.copy()
    _draw_geometry(out, cal, c)
    pt = min(track.points, key=lambda p: abs(p.idx - frame_idx))
    x1, y1, x2, y2 = map(int, pt.bbox)
    cv2.rectangle(out, (x1, y1), (x2, y2), (0, 255, 255), 3)
    cv2.putText(out, f"#{track.id} {track.cls.value}", (x1, max(20, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    meas = ", ".join(f"{k}={v}" for k, v in c.measurement.items() if not isinstance(v, (dict, list)))
    lines = [f"{c.type.value}  cam={camera_id}  t={t:.2f}s  frame={frame_idx}",
             f"signal={signal or '-'}", meas[:110]]
    for i, line in enumerate(lines):
        cv2.putText(out, line, (12, 30 + 28 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
        cv2.putText(out, line, (12, 30 + 28 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return out


def still_moments(c: Candidate, track: Track) -> list[int]:
    if c.type in (ViolationType.RED_LIGHT, ViolationType.ILLEGAL_TURN):
        before = max((p.idx for p in track.points if p.idx < c.end_idx), default=c.start_idx)
        after = min((p.idx for p in track.points if p.idx > c.end_idx), default=c.end_idx)
        return [before, c.end_idx, after]
    mid = (c.start_idx + c.end_idx) // 2
    return [c.start_idx, mid, c.end_idx]


def cut_clip(src: str, dst: Path, start_s: float, end_s: float) -> bool:
    if not shutil.which("ffmpeg"):
        log.warning("ffmpeg not found; skipping clip")
        return False
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0, start_s):.3f}", "-i", src,
           "-t", f"{end_s - max(0, start_s):.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "23", str(dst)]
    return subprocess.run(cmd).returncode == 0


class EvidenceBuilder:
    def __init__(self, out_root: str, camera_id: str, blur: FaceBlurrer | None = None):
        self.root = Path(out_root)
        self.camera_id = camera_id
        self.blur = blur or FaceBlurrer()

    def build(self, vid: str, src: str, c: Candidate, track: Track, cal: CalibrationModel,
              frames: dict[int, np.ndarray], signals: dict[int, str], fps: float,
              plate=None, plate_crop=None) -> dict:
        d = self.root / vid
        d.mkdir(parents=True, exist_ok=True)
        assets = []
        if plate_crop is not None and plate_crop.size:
            p = d / "plate.jpg"
            cv2.imwrite(str(p), plate_crop, [cv2.IMWRITE_JPEG_QUALITY, 95])
            assets.append(p)
        for i, idx in enumerate(still_moments(c, track), 1):
            img = frames.get(idx)
            if img is None:
                continue
            img = annotate(self.blur(img), cal, c, track, idx, signals.get(idx), self.camera_id, idx / fps)
            p = d / f"still_{i}.jpg"
            cv2.imwrite(str(p), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
            assets.append(p)

        pre, post = WINDOWS[c.type]
        start, end = c.start_t - pre, min(c.end_t + post, c.start_t - pre + MAX_CLIP_S)
        clip = d / "clip.mp4"
        raw = d / "_raw.mp4"
        if cut_clip(src, raw, start, end):
            self._blur_clip(raw, clip)
            raw.unlink(missing_ok=True)
            assets.append(clip)

        at = min(track.points, key=lambda q: abs(q.idx - c.end_idx))  # where it was at the event
        manifest = {
            "id": vid, "camera_id": self.camera_id, "type": c.type.value, "track_id": c.track_id,
            "bbox": [round(v, 1) for v in at.bbox],
            "vehicle_class": track.cls.value, "start_frame": c.start_idx, "end_frame": c.end_idx,
            "start_t": round(c.start_t, 3), "end_t": round(c.end_t, 3), "measurement": c.measurement,
            "confidence": round(c.confidence, 3), "calibration_version": cal.version,
            "plate": asdict(plate) if plate else None,
            "assets": [{"file": a.name, "sha256": sha256(a)} for a in assets],
            "state": "PENDING_REVIEW",
        }
        (d / "candidate.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
        return manifest

    def _blur_clip(self, src: Path, dst: Path):
        cap = cv2.VideoCapture(str(src))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        tmp = dst.with_suffix(".tmp.mp4")
        wr = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        while True:
            ok, f = cap.read()
            if not ok:
                break
            wr.write(self.blur(f))
        cap.release(); wr.release()
        # re-encode to H.264 so browsers can play it
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-preset", "veryfast", str(dst)])
            tmp.unlink(missing_ok=True)
        else:
            tmp.rename(dst)
