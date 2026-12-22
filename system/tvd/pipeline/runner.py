"""The violation pipeline (SDD 4.4): one video + one camera calibration -> flagged vehicles + evidence.

  tvd-run --video data/raw/cam1/clip.mp4 --calibration calibrations/cam1.json --camera cam1

Pass 1 (`_find_violations`) decodes the video once. For every frame:
    detect vehicles -> track them -> read the traffic signal -> apply each violation rule -> merge repeats
Pass 2 (`_write_evidence`) seeks back only to the frames it needs and writes, per flagged vehicle,
    three stills, a short clip, the plate read (if a plate reader is given) and a manifest.
"""
from __future__ import annotations

import argparse
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import cv2

from tvd.calibration.model import CalibrationModel
from tvd.core.config import DEFAULT, Config
from tvd.core.types import Candidate, FrameContext, Track
from tvd.evidence.builder import EvidenceBuilder, still_moments
from tvd.ingest.reader import FileReader
from tvd.perception.detector import DEFAULT_WEIGHTS, Detector, UltralyticsDetector
from tvd.perception.signal import SignalClassifier, TimingCsvSignal
from tvd.perception.tracker import ByteTracker
from tvd.pipeline.annotate import draw_preview, render_annotated
from tvd.violations.base import ViolationDetector
from tvd.violations.dedup import Deduplicator, merge_wrong_way
from tvd.violations.illegal_stop import IllegalStopDetector
from tvd.violations.illegal_turn import IllegalTurnDetector
from tvd.violations.red_light import RedLightDetector
from tvd.violations.speeding import SpeedScreener
from tvd.violations.wrong_way import WrongWayDetector

log = logging.getLogger("tvd")

# One rule per violation type. Each runs on every camera and stays silent unless the calibration
# has the geometry it needs (a stop line, a one-way lane, a no-stopping zone, ...).
RULES: dict[str, type[ViolationDetector]] = {
    "red_light": RedLightDetector,
    "illegal_turn": IllegalTurnDetector,
    "wrong_way": WrongWayDetector,
    "speeding": SpeedScreener,
    "illegal_stop": IllegalStopDetector,
}


@dataclass
class Scan:
    """What pass 1 learned about a video."""
    tracks: dict[int, Track] = field(default_factory=dict)   # every vehicle followed, by track id
    signals: dict[int, str] = field(default_factory=dict)    # frame index -> signal colour read
    candidates: list[Candidate] = field(default_factory=list)  # flagged vehicles
    frames: int = 0                                          # frames processed
    last_idx: int | None = None                              # index of the last frame processed


def run(video: str, calibration: str, camera_id: str, out_root: str = "data/evidence",
        detector: Detector | None = None, modules: list[str] | None = None, stride: int = 1,
        signal_csv: str | None = None, preview: str | None = None, max_seconds: float | None = None,
        plates: "object | None" = None, cfg: Config = DEFAULT,
        progress=None, cancelled=None, job_id: str | None = None,
        annotated: str | None = None) -> dict:
    """Run the whole pipeline on one video and return a summary with one manifest per flagged vehicle.

    modules     names from RULES to apply (default: all)
    stride      process every n-th frame
    signal_csv  hand-annotated signal phases, for cameras whose signal head is not in view
    preview     write a debug video (every track and the drawn geometry) to this path
    annotated   write the result video (flagged vehicles marked) to this path
    plates      a tvd.alpr VehiclePlateReader; when given, each flagged vehicle's plate is read
    progress(done_frames, total_frames) and cancelled() -> bool are hooks for the web app
    """
    cal = CalibrationModel.load(calibration)
    for w in cal.h_result.warnings:
        log.warning("calibration: %s", w)
    fps, total = _video_info(video)
    fps_eff = fps / stride
    log.info("video %s: %.2f fps, %d frames, stride %d -> fps_eff %.2f", video, fps, total, stride, fps_eff)
    if cal.speed_zone and fps_eff < cfg.speed_min_fps:
        log.warning("fps_eff %.1f < %.0f: speed screening disabled", fps_eff, cfg.speed_min_fps)

    rules = [RULES[name](cfg) for name in (modules or list(RULES))]
    scan = _find_violations(video, cal, _pick_detector(detector, cal, cfg), rules, fps_eff, total, stride,
                            cfg, signal_csv, preview, max_seconds, progress, cancelled)

    if annotated and scan.frames:
        render_annotated(video, annotated, cal, scan.tracks, scan.signals, scan.candidates, stride, scan.last_idx)

    job_id = job_id or time.strftime("%Y%m%d-%H%M%S")
    manifests = _write_evidence(video, cal, camera_id, f"{out_root}/{job_id}", scan, fps, plates, cfg)

    summary = {"job_id": job_id, "video": video, "camera_id": camera_id, "fps": fps,
               "fps_eff": fps_eff, "frames_processed": scan.frames, "tracks": len(scan.tracks),
               "duration_s": round(scan.frames / fps_eff, 3) if fps_eff else 0.0,
               "calibration_status": cal.h_result.status.value,
               "turn_track_quality_failures": sum(getattr(r, "track_quality_failures", 0) for r in rules),
               "candidates": manifests}
    Path(f"{out_root}/{job_id}").mkdir(parents=True, exist_ok=True)
    Path(f"{out_root}/{job_id}/job.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    log.info("evidence written to %s/%s", out_root, job_id)
    return summary


# ---- pass 1: find the violations ------------------------------------------

def _find_violations(video: str, cal: CalibrationModel, detector: Detector, rules: list[ViolationDetector],
                     fps_eff: float, total: int, stride: int, cfg: Config, signal_csv: str | None,
                     preview: str | None, max_seconds: float | None, progress, cancelled) -> Scan:
    tracker = ByteTracker(fps_eff, cfg.track_max_age_s, cal.to_world if cal.H is not None else None,
                          cal.frame_size)
    signal_reader = _pick_signal_reader(cal, fps_eff, cfg, signal_csv)
    dedup = Deduplicator(cfg)

    scan = Scan()
    preview_writer = None
    ctx = None
    t0 = time.time()
    for frame in FileReader(video).frames(stride):
        if max_seconds and frame.t > max_seconds:
            break
        if cancelled and cancelled():
            break
        if progress and frame.idx % 25 == 0:
            progress(frame.idx, total)
        scan.frames += 1
        scan.last_idx = frame.idx

        tracks = tracker.update(detector.detect(frame.image), frame.idx, frame.t)
        for tr in tracks:
            scan.tracks[tr.id] = tr
        signal = signal_reader.update(frame) if signal_reader else None
        if signal:
            scan.signals[frame.idx] = signal.state.value

        ctx = FrameContext(frame, cal, signal, fps_eff)
        for rule in rules:
            for c in rule.update(tracks, ctx):
                dedup.add(c)
        for ended in tracker.finished():
            for rule in rules:
                for c in rule.on_track_end(ended, ctx):
                    dedup.add(c)
        scan.candidates += dedup.ready(frame.t)

        if preview:
            if preview_writer is None:
                h, w = frame.image.shape[:2]
                preview_writer = cv2.VideoWriter(preview, cv2.VideoWriter_fourcc(*"mp4v"), fps_eff, (w, h))
            preview_writer.write(draw_preview(frame.image.copy(), tracks, cal, signal))
        if scan.frames % 250 == 0:
            log.info("frame %d/%d  %.1f fps  tracks=%d  candidates=%d", frame.idx, total,
                     scan.frames / (time.time() - t0), len(scan.tracks), len(scan.candidates))

    # end of video: close every open track and let the rules settle what is still pending
    for ended in tracker.flush():
        for rule in rules:
            for c in rule.on_track_end(ended, ctx):
                dedup.add(c)
    for rule in rules:
        for c in rule.finalize():
            dedup.add(c)
    scan.candidates += dedup.flush()
    if _uses_motion_detector(cal):  # a motion blob can split; real detections are kept apart
        scan.candidates = merge_wrong_way(scan.candidates, cfg.wrong_way_merge_gap_s)
    if preview_writer:
        preview_writer.release()
    log.info("pass 1 done: %d frames in %.0fs, %d candidates", scan.frames, time.time() - t0,
             len(scan.candidates))
    return scan


def _video_info(video: str) -> tuple[float, int]:
    reader = FileReader(video)
    reader.open()
    fps, total = reader.fps(), reader.frame_count()
    reader.close()
    return fps, total


def _uses_motion_detector(cal: CalibrationModel) -> bool:
    """Thermal and low-light cameras, where the object detector sees nothing (perception/motion.py)."""
    return cal.doc.get("detector") == "motion"


def _pick_detector(detector: Detector | None, cal: CalibrationModel, cfg: Config) -> Detector:
    if _uses_motion_detector(cal):
        from tvd.perception.motion import MotionDetector
        return MotionDetector()
    return detector or UltralyticsDetector(score_threshold=cfg.det_score_threshold)


def _pick_signal_reader(cal: CalibrationModel, fps_eff: float, cfg: Config, signal_csv: str | None):
    """Signal phases from a hand-annotated CSV if given, else read from the drawn signal region."""
    if signal_csv:
        return TimingCsvSignal(signal_csv)
    if cal.signal_roi is not None:
        return SignalClassifier(cal.signal_roi, fps_eff, cfg, cal.signal_hues, cal.signal_min_sat)
    return None


# ---- pass 2: evidence for each flagged vehicle ----------------------------

def _write_evidence(video: str, cal: CalibrationModel, camera_id: str, out_dir: str, scan: Scan,
                    fps: float, plates, cfg: Config) -> list[dict]:
    builder = EvidenceBuilder(out_dir, camera_id)
    needed: list[set[int]] = []  # per candidate: the frames its stills and plate read use
    for c in scan.candidates:
        track = scan.tracks[c.track_id]
        idxs = set(still_moments(c, track))
        if plates is not None:
            idxs |= _plate_frames(track, cfg.plate_max_frames)
        needed.append(idxs)
    frames = _grab_frames(video, set().union(*needed) if needed else set())

    manifests = []
    for c, idxs in zip(scan.candidates, needed):
        track = scan.tracks[c.track_id]
        plate = plates.read(track, {k: frames[k] for k in idxs if k in frames}) if plates else None
        vid = f"{c.type.value.lower()}-{c.track_id}-{uuid.uuid4().hex[:6]}"
        manifests.append(builder.build(vid, video, c, track, cal, frames, scan.signals, fps, plate,
                                       plate_crop=getattr(plates, "last_crop", None) if plate else None))
    return manifests


def _plate_frames(track, n: int) -> set[int]:
    """Frames to try a plate read on: the n in which the vehicle is largest, so nearest the camera.
    The moment of the violation is often not the moment the plate is most readable."""
    area = lambda p: (p.bbox[2] - p.bbox[0]) * (p.bbox[3] - p.bbox[1])
    return {p.idx for p in sorted(track.points, key=area, reverse=True)[:n]}


def _grab_frames(video: str, idxs: set[int]) -> dict:
    out = {}
    if not idxs:
        return out
    cap = cv2.VideoCapture(video)
    for idx in sorted(idxs):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, img = cap.read()
        if ok:
            out[idx] = img
    cap.release()
    return out


def main():
    ap = argparse.ArgumentParser(description="Run the violation pipeline on a video file")
    ap.add_argument("--video", required=True)
    ap.add_argument("--calibration", required=True)
    ap.add_argument("--camera", default="cam1")
    ap.add_argument("--out", default="data/evidence")
    ap.add_argument("--weights", default=DEFAULT_WEIGHTS, help="Ultralytics weights (COCO or fine-tuned)")
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--device", default=None, help="cpu, mps, 0 ...")
    ap.add_argument("--modules", default=",".join(RULES), help="violation rules to apply")
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--signal-csv", help="signal timing fallback CSV (start_s,end_s,state)")
    ap.add_argument("--preview", help="write an annotated debug video here")
    ap.add_argument("--annotated", help="write a result video with the violating vehicles marked here")
    ap.add_argument("--max-seconds", type=float)
    ap.add_argument("--plate-weights", help="plate detector weights; enables ALPR")
    ap.add_argument("--plate-grammar", action="store_true",
                    help="check plate reads against the Ethiopian layouts (off for foreign footage)")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    det = UltralyticsDetector(a.weights, DEFAULT.det_score_threshold, a.imgsz, a.device)
    plates = None
    if a.plate_weights:
        from tvd.alpr.recognizer import FastPlateOcrRecognizer, PlateDetector, VehiclePlateReader
        plates = VehiclePlateReader(PlateDetector(a.plate_weights), FastPlateOcrRecognizer(),
                               min_width_px=DEFAULT.plate_min_width_px,
                               min_char_conf=DEFAULT.plate_min_char_conf, grammar=a.plate_grammar)
    s = run(a.video, a.calibration, a.camera, a.out, det, a.modules.split(","), a.stride,
            a.signal_csv, a.preview, a.max_seconds, plates, annotated=a.annotated)
    by_type: dict[str, int] = {}
    for c in s["candidates"]:
        by_type[c["type"]] = by_type.get(c["type"], 0) + 1
    print(json.dumps({"job_id": s["job_id"], "tracks": s["tracks"], "candidates": by_type}, indent=2))


if __name__ == "__main__":
    main()
