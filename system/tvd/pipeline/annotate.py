"""Annotated result video for a violation job (shown on the job page of the dashboard).

Rendered in a second pass, after the rules have finished, because a violation is only
confirmed a moment after it happens: this way the vehicle is marked from the exact frame
in which it crossed, not from the frame in which the system became sure.

  grey boxes      every tracked vehicle
  amber line      stop line
  top left        the signal state the system read
  red box + tag   a vehicle from the moment of its violation
  bottom banner   shown for a few seconds after each violation
  top right       running count of violations
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from tvd.calibration.model import CalibrationModel
from tvd.core.types import Candidate, Track
from tvd.ingest.reader import FileReader

LABEL = {"RED_LIGHT": "RED LIGHT", "ILLEGAL_TURN": "ILLEGAL TURN",
         "SPEEDING_SCREENING": "SPEEDING", "ILLEGAL_STOP": "ILLEGAL STOP"}
SIGNAL_BGR = {"RED": (60, 60, 235), "AMBER": (40, 170, 245), "GREEN": (90, 190, 70)}
RED, AMBER, GREY, WHITE, DARK = (60, 60, 235), (40, 170, 245), (190, 190, 190), (255, 255, 255), (24, 22, 20)
BANNER_S = 3.0
FONT = cv2.FONT_HERSHEY_SIMPLEX


def _tag(img, text: str, org: tuple[int, int], scale: float, fg, bg, thick: int = 1, pad: int = 5):
    """Text on a filled box; org is the top-left corner of the box. Returns the box size."""
    (tw, th), base = cv2.getTextSize(text, FONT, scale, thick)
    x, y = org
    h, w = img.shape[:2]
    x = max(0, min(x, w - tw - 2 * pad))
    y = max(0, min(y, h - th - base - 2 * pad))
    cv2.rectangle(img, (x, y), (x + tw + 2 * pad, y + th + base + 2 * pad), bg, -1)
    cv2.putText(img, text, (x + pad, y + pad + th), FONT, scale, fg, thick, cv2.LINE_AA)
    return tw + 2 * pad, th + base + 2 * pad


def label(c: Candidate) -> str:
    if c.measurement.get("variant") == "wrong_way":
        return "WRONG WAY"
    return LABEL.get(c.type.value, c.type.value)


def describe(c: Candidate, track: Track) -> str:
    if c.measurement.get("variant") == "wrong_way":
        return f"driving against the lane direction ({c.measurement.get('heading_diff_deg', '?')} deg off)"
    what = track.cls.value.replace("_", " ")
    if c.type.value == "ILLEGAL_TURN" and "exit" in c.measurement:
        return f"movement not permitted from this lane (left via {c.measurement['exit'].replace('_', ' ').lower()})"
    if c.type.value == "ILLEGAL_STOP" and "threshold_s" in c.measurement:
        return f"{what}, stopped over {c.measurement['threshold_s']:g} s in a no-stopping zone"
    if c.type.value == "RED_LIGHT" and "signal_red_elapsed_s" in c.measurement:
        return f"{what}, {c.measurement['signal_red_elapsed_s']:.1f} s into red"
    return what


def draw_preview(img, tracks: list[Track], cal: CalibrationModel, signal):
    """Debug frame (tvd-run --preview): every live track with its recent path, the drawn geometry
    and the signal state. Drawn during pass 1, so it cannot mark violations."""
    for s in cal.stop_lines:
        cv2.line(img, tuple(map(int, s.pts[0])), tuple(map(int, s.pts[1])), (0, 0, 255), 2)
    for z in cal.entry_zones + cal.exit_zones + cal.restricted:
        cv2.polylines(img, [np.array(z.polygon.exterior.coords, dtype=np.int32)], True, (255, 200, 0), 1)
    if cal.signal_roi is not None:
        cv2.polylines(img, [cal.signal_roi], True, (255, 255, 255), 1)
    for tr in tracks:
        x1, y1, x2, y2 = map(int, tr.last.bbox)
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 255, 0), 2)
        cv2.putText(img, f"{tr.id}", (x1, y1 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        pts = [tuple(map(int, p.foot)) for p in tr.points[-30:]]
        for a, b in zip(pts, pts[1:]):
            cv2.line(img, a, b, (0, 255, 0), 1)
    if signal is not None:
        cv2.putText(img, f"signal: {signal.state.value}", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                    (255, 255, 255), 2)
    return img


def render_annotated(video: str, out_path: str | Path, cal: CalibrationModel, tracks: dict[int, Track],
                     signals: dict[int, str], candidates: list[Candidate], stride: int = 1,
                     last_idx: int | None = None) -> bool:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    by_frame: dict[int, list[tuple[Track, object]]] = {}
    for tr in tracks.values():
        if tr.cls.is_vehicle:
            for p in tr.points:
                by_frame.setdefault(p.idx, []).append((tr, p))
    events = sorted(candidates, key=lambda c: c.end_idx)
    flagged_from = {}  # track id -> (frame idx of the violation, its number, candidate)
    for n, c in enumerate(events, 1):
        flagged_from.setdefault(c.track_id, (c.end_idx, n, c))
        for tid in c.measurement.get("merged_tracks", []):  # later pieces of the same vehicle
            flagged_from.setdefault(tid, (c.end_idx, n, c))

    reader = FileReader(video)
    reader.open()
    fps = reader.fps() / stride
    reader.close()
    tmp = out_path.with_name("_annotated.mp4")
    writer = None
    for frame in reader.frames(stride):
        if last_idx is not None and frame.idx > last_idx:
            break
        img = frame.image
        h, w = img.shape[:2]
        k = w / 854.0  # drawing scale: sizes below are tuned for an 854 px wide frame
        thin, bold = max(1, round(k)), max(2, round(3 * k))
        if writer is None:
            writer = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))

        for s in cal.stop_lines:
            cv2.line(img, tuple(map(int, s.pts[0])), tuple(map(int, s.pts[1])), AMBER, max(2, round(2 * k)), cv2.LINE_AA)

        for lane in cal.lanes:  # one-way lanes: outline and an arrow in the legal direction
            if lane.one_way and lane.direction:
                pts = np.array(lane.polygon.exterior.coords, dtype=np.int32)
                cv2.polylines(img, [pts], True, AMBER, thin, cv2.LINE_AA)
                cx, cy = lane.polygon.centroid.x, lane.polygon.centroid.y
                n = float(np.hypot(*lane.direction)) or 1.0
                dx, dy = lane.direction[0] / n * 34 * k, lane.direction[1] / n * 34 * k
                cv2.arrowedLine(img, (int(cx - dx), int(cy - dy)), (int(cx + dx), int(cy + dy)), AMBER,
                                max(2, round(2 * k)), cv2.LINE_AA, tipLength=0.3)

        names = {z["id"]: z.get("label", z["id"]) for key in ("lanes", "exit_zones") for z in cal.doc.get(key, [])}
        shapes = [l for l in cal.lanes if l.permitted] + (cal.exit_zones if cal.entry_zones else [])
        for z in shapes:  # turn rule: the restricted lane and the places a vehicle can leave to
            pts = np.array(z.polygon.exterior.coords, dtype=np.int32)
            cv2.polylines(img, [pts], True, AMBER, thin, cv2.LINE_AA)
            x0, y0 = pts[:, 0].min(), pts[:, 1].min()
            _tag(img, names[z.id].replace("_", " "), (int(x0) + 4, int(y0) + 4), 0.45 * k, AMBER, (30, 30, 30))

        stop_names = {z["id"]: z.get("label", "NO STOPPING") for z in cal.doc.get("restricted", [])}
        for z in cal.restricted:  # stop rule: the zones where standing still is not allowed
            pts = np.array(z.polygon.exterior.coords, dtype=np.int32)
            cv2.polylines(img, [pts], True, AMBER, max(2, round(2 * k)), cv2.LINE_AA)
            _tag(img, stop_names[z.id], (int(pts[:, 0].min()) + 4, int(pts[:, 1].max()) + 6), 0.45 * k, AMBER, (30, 30, 30))

        hot = []
        for tr, p in by_frame.get(frame.idx, []):
            f = flagged_from.get(tr.id)
            if f and frame.idx >= f[0]:
                hot.append((tr, p, f))
            else:
                x1, y1, x2, y2 = map(int, p.bbox)
                cv2.rectangle(img, (x1, y1), (x2, y2), GREY, thin, cv2.LINE_AA)
        for tr, p, (_, n, c) in hot:  # drawn last so they stay on top
            x1, y1, x2, y2 = map(int, p.bbox)
            cv2.rectangle(img, (x1, y1), (x2, y2), RED, bold, cv2.LINE_AA)
            _tag(img, f"#{n} {label(c)}", (x1, y1 - round(24 * k)),
                 0.5 * k, WHITE, RED, thin, round(4 * k))

        state = signals.get(frame.idx)
        if state:
            _tag(img, f"SIGNAL {state}", (round(12 * k), round(12 * k)), 0.55 * k,
                 DARK if state == "AMBER" else WHITE, SIGNAL_BGR.get(state, (90, 90, 90)), thin, round(6 * k))
        seen = [c for c in events if c.end_idx <= frame.idx]
        text = f"VIOLATIONS {len(seen)}"
        (tw, _), _ = cv2.getTextSize(text, FONT, 0.55 * k, thin)
        _tag(img, text, (w - tw - round(24 * k), round(12 * k)), 0.55 * k, WHITE,
             RED if seen else DARK, thin, round(6 * k))

        recent = [c for c in seen if frame.t - c.end_t <= BANNER_S]
        if recent:
            c = recent[-1]
            n = events.index(c) + 1
            bar_h = round(40 * k)
            band = img[h - bar_h:h].copy()
            cv2.rectangle(img, (0, h - bar_h), (w, h), RED, -1)
            img[h - bar_h:h] = cv2.addWeighted(img[h - bar_h:h], 0.88, band, 0.12, 0)
            msg = f"VIOLATION #{n}: {label(c)}  |  {describe(c, tracks[c.track_id])}"
            cv2.putText(img, msg, (round(14 * k), h - round(14 * k)), FONT, 0.6 * k, WHITE, max(1, round(1.5 * k)), cv2.LINE_AA)
        writer.write(img)

    if writer is None:
        return False
    writer.release()
    # browsers cannot play OpenCV's mp4v: re-encode to H.264 when ffmpeg is there
    if shutil.which("ffmpeg"):
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "21",
                            "-movflags", "+faststart", str(out_path)])
        if r.returncode == 0:
            tmp.unlink(missing_ok=True)
            return True
    tmp.replace(out_path)
    return True
