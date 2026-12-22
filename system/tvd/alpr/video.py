"""Plate reading over a whole video: detect -> track -> OCR -> per-track fusion -> merge by text.

Used by tools/plate_test.py (CLI) and the web app's "plates" jobs.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from .fusion import RawRead, fuse
from .recognizer import FastPlateOcrRecognizer, sharpness

DEFAULT_WEIGHTS = "data/models/plate/license-plate-finetune-v1s.pt"


def norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s.upper())


@dataclass
class PlateOptions:
    conf: float = 0.35
    imgsz: int = 1280
    device: Optional[str] = None
    stride: int = 1
    min_width: float = 60.0      # below this width (px) a plate is counted but not read
    grammar: bool = False        # True = Ethiopian unified layout check (ABC1234)
    merge_gap_s: float = 3.0     # merge track fragments with the same text within this gap


class VideoPlateReader:
    """Loads models once; call run() per video."""

    def __init__(self, weights: str = DEFAULT_WEIGHTS, ocr_model: str = "cct-s-v2-global-model"):
        from ultralytics import YOLO

        self.det = YOLO(weights)
        self.ocr = FastPlateOcrRecognizer(ocr_model)

    def run(self, video: str | Path, opts: PlateOptions = PlateOptions(), out_dir: str | Path | None = None,
            progress: Callable[[int, int], None] | None = None,
            cancelled: Callable[[], bool] | None = None) -> dict:
        import supervision as sv

        video = Path(video)
        out = Path(out_dir) if out_dir else None
        if out:
            (out / "crops").mkdir(parents=True, exist_ok=True)
        cap = cv2.VideoCapture(str(video))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        tracker = sv.ByteTrack(frame_rate=max(1, int(round(fps / opts.stride))), lost_track_buffer=int(fps))
        reads: dict[int, list[RawRead]] = defaultdict(list)
        widths: dict[int, list[float]] = defaultdict(list)
        span: dict[int, list[float]] = {}
        best: dict[int, tuple[float, np.ndarray, int]] = {}
        writer = None
        tmp_video = out / "_annotated.mp4" if out else None
        idx, frames, with_plate = -1, 0, 0
        while True:
            ok, img = cap.read()
            if not ok:
                break
            idx += 1
            if idx % opts.stride:
                continue
            if cancelled and cancelled():
                break
            frames += 1
            t = idx / fps
            r = self.det.predict(img, conf=opts.conf, imgsz=opts.imgsz, device=opts.device, verbose=False)[0]
            d = tracker.update_with_detections(sv.Detections.from_ultralytics(r))
            with_plate += bool(len(d))
            h, w = img.shape[:2]
            crops, meta = [], []
            for (x1, y1, x2, y2), tid in zip(d.xyxy, d.tracker_id):
                tid = int(tid)
                pw, ph = x2 - x1, y2 - y1
                X1, Y1 = int(max(0, x1 - 0.06 * pw)), int(max(0, y1 - 0.12 * ph))
                X2, Y2 = int(min(w, x2 + 0.06 * pw)), int(min(h, y2 + 0.12 * ph))
                crop = img[Y1:Y2, X1:X2]
                if crop.size == 0:
                    continue
                widths[tid].append(float(pw))
                span.setdefault(tid, [t, t])[1] = t
                box = (int(x1), int(y1), int(x2), int(y2))
                if pw < opts.min_width:
                    meta.append((tid, float(pw), 0.0, box, None))
                    continue
                crops.append(crop)
                meta.append((tid, float(pw), sharpness(crop), box, len(crops) - 1))
            results = self.ocr.read_many(crops)
            for tid, pw, sh, box, ci in meta:
                if ci is None:
                    continue
                text, conf = results[ci]
                reads[tid].append(RawRead(norm(text), conf, idx, pw, sh))
                score = pw * sh
                if tid not in best or score > best[tid][0]:
                    best[tid] = (score, crops[ci].copy(), idx)
            if out:
                if writer is None:
                    writer = cv2.VideoWriter(str(tmp_video), cv2.VideoWriter_fourcc(*"mp4v"),
                                             fps / opts.stride, (w, h))
                vis = img.copy()
                for tid, pw, _, (x1, y1, x2, y2), ci in meta:
                    small = ci is None
                    label = f"#{tid} " + ("too small" if small else norm(results[ci][0]))
                    col = (0, 165, 255) if small else (0, 220, 0)
                    cv2.rectangle(vis, (x1, y1), (x2, y2), col, 2)
                    for c, th in (((0, 0, 0), 4), (col, 2)):
                        cv2.putText(vis, label, (x1, max(22, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.8, c, th)
                writer.write(vis)
            if progress and frames % 10 == 0:
                progress(idx + 1, total)
        cap.release()
        if writer:
            writer.release()
            _to_h264(tmp_video, out / "annotated.mp4")
        if progress:
            progress(total, total)

        tracks = []
        for tid in sorted(widths):
            fused = fuse(reads.get(tid, []), grammar=opts.grammar)
            texts = [r.text for r in reads.get(tid, [])]
            tracks.append({
                "track_ids": [tid],
                "text": fused.text if fused else "",
                "partial": bool(fused.partial) if fused else True,
                "mean_char_conf": round(float(np.mean(fused.char_conf)), 3) if fused and fused.char_conf else None,
                "frames_seen": len(widths[tid]),
                "frames_read": len(texts),
                "agreement": round(texts.count(fused.text) / len(texts), 3) if fused and texts else 0.0,
                "median_width_px": round(float(np.median(widths[tid])), 1),
                "start_s": round(span[tid][0], 2), "end_s": round(span[tid][1], 2),
                "best_frame": best[tid][2] if tid in best else None,
                "_best": best.get(tid),
            })
        plates = _merge(tracks, opts.merge_gap_s)
        for i, p in enumerate(plates):
            b = p.pop("_best")
            p["id"] = i + 1
            p["crop"] = None
            if out and b is not None:
                name = f"crops/plate_{i + 1}.jpg"
                cv2.imwrite(str(out / name), b[1])
                p["crop"] = name
            p["status"] = ("unreadable" if not p["text"] else
                           "low_confidence" if p["partial"] or p["agreement"] < 0.5 else "read")
        return {"video": video.name, "fps": fps, "frames": frames, "frames_with_plate": with_plate,
                "annotated_video": "annotated.mp4" if out and writer else None,
                "plates": plates}


def _merge(tracks: list[dict], gap_s: float) -> list[dict]:
    """Join fragments of one plate (tracker ID switches) that read the same text (SDD 3.13).
    Unread fragments that never got a read are dropped if tiny/short (likely false detections)."""
    readable = sorted((t for t in tracks if t["text"]), key=lambda t: t["start_s"])
    merged: list[dict] = []
    for t in readable:
        m = next((m for m in merged if m["text"] == t["text"] and t["start_s"] - m["end_s"] <= gap_s), None)
        if m is None:
            merged.append(t)
            continue
        n_m, n_t = m["frames_read"], t["frames_read"]
        m["track_ids"] += t["track_ids"]
        m["agreement"] = round((m["agreement"] * n_m + t["agreement"] * n_t) / max(1, n_m + n_t), 3)
        m["frames_seen"] += t["frames_seen"]
        m["frames_read"] += n_t
        m["median_width_px"] = max(m["median_width_px"], t["median_width_px"])
        m["end_s"] = max(m["end_s"], t["end_s"])
        m["partial"] = m["partial"] and t["partial"]
        if t["_best"] and (not m["_best"] or t["_best"][0] > m["_best"][0]):
            m["_best"], m["best_frame"] = t["_best"], t["best_frame"]
    # keep unread tracks only if they were seen long enough to matter (reported as unreadable)
    unread = [t for t in tracks if not t["text"] and t["frames_seen"] >= 15]
    return sorted(merged + unread, key=lambda t: t["start_s"])


def _to_h264(src: Path, dst: Path):
    """Browsers can't play OpenCV's mp4v; re-encode to H.264 if ffmpeg exists."""
    if shutil.which("ffmpeg"):
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "26", str(dst)])
        if r.returncode == 0:
            src.unlink(missing_ok=True)
            return
    src.rename(dst)
