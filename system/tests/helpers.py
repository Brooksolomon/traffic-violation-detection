"""Synthetic tracks and contexts so violation rules can be tested without video (SDD 10.1)."""
from __future__ import annotations

import numpy as np

from tvd.calibration.model import CalibrationModel
from tvd.core.types import (Frame, FrameContext, SignalColor, SignalState, Track, TrackPoint,
                            VehicleClass)

# 100 px = 10 m: a simple metric grid so the homography is a scale
REF = [{"img": [x, y], "world": [x / 10, y / 10]} for x, y in
       [(0, 0), (1000, 0), (1000, 1000), (0, 1000), (500, 300), (200, 800)]]

BLANK = np.zeros((1000, 1000, 3), np.uint8)


def calib(**extra) -> CalibrationModel:
    doc = {"frame_size": [1000, 1000], "stop_lines": [], "lanes": [], "entry_zones": [],
           "exit_zones": [], "restricted": [], "reference_points": REF}
    doc.update(extra)
    return CalibrationModel(doc)


def point(cal, idx, t, foot, cls=VehicleClass.PRIVATE_CAR, w=40, h=30):
    x, y = foot
    bbox = (x - w / 2, y - h, x + w / 2, y)
    return TrackPoint(idx, t, bbox, (x, y), cal.to_world((x, y)), cls, 0.9)


class Sim:
    """Replays a list of (t, foot) samples for one track through a rule."""

    def __init__(self, cal, fps=25.0):
        self.cal, self.fps = cal, fps

    def run(self, rule, path, signal_fn=None, tid=1, cls=VehicleClass.PRIVATE_CAR):
        tr = Track(tid)
        out = []
        for i, foot in enumerate(path):
            t = i / self.fps
            tr.points.append(point(self.cal, i, t, foot, cls))
            sig = signal_fn(i, t) if signal_fn else None
            ctx = FrameContext(Frame(i, t, BLANK), self.cal, sig, self.fps)
            out += rule.update([tr], ctx)
        out += rule.on_track_end(tr, None)
        return out


def red_since(since_t, known=True):
    return lambda i, t: SignalState(i, t, SignalColor.RED if t >= since_t else SignalColor.GREEN,
                                    since_t if t >= since_t else 0.0, known)
