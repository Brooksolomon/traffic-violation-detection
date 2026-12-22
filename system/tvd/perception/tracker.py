"""Tracking by detection (SDD 3.5). ByteTrack via `supervision`."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Optional

import numpy as np

from tvd.core.types import Detection, Track, TrackPoint, TrackStatus, VehicleClass
from tvd.core.geometry import foot_point

_CLASSES = list(VehicleClass)


class Tracker(ABC):
    @abstractmethod
    def update(self, dets: list[Detection], frame_idx: int, t: float) -> list[Track]:
        """Return tracks updated this frame (active)."""

    @abstractmethod
    def finished(self) -> list[Track]:
        """Pop tracks that ended since the last call."""


class ByteTracker(Tracker):
    def __init__(self, fps: float, max_age_s: float = 1.5,
                 to_world: Optional[Callable] = None, frame_size: tuple[int, int] | None = None):
        import supervision as sv

        self._sv = sv
        self.bt = sv.ByteTrack(lost_track_buffer=max(1, int(round(max_age_s * fps))),
                               frame_rate=int(round(fps)))
        self.max_age_s = max_age_s
        self.to_world = to_world
        self.frame_size = frame_size
        self.tracks: dict[int, Track] = {}
        self._ended: list[Track] = []

    def _edge_cropped(self, bbox) -> bool:
        if not self.frame_size:
            return False
        w, h = self.frame_size
        x1, y1, x2, y2 = bbox
        return x1 <= 2 or y1 <= 2 or x2 >= w - 2 or y2 >= h - 2

    def update(self, dets: list[Detection], frame_idx: int, t: float) -> list[Track]:
        sv = self._sv
        if dets:
            d = sv.Detections(
                xyxy=np.array([x.bbox for x in dets], dtype=np.float32),
                confidence=np.array([x.score for x in dets], dtype=np.float32),
                class_id=np.array([_CLASSES.index(x.cls) for x in dets], dtype=int),
            )
        else:
            d = sv.Detections.empty()
        d = self.bt.update_with_detections(d)

        updated = []
        for bbox, score, cid, tid in zip(d.xyxy, d.confidence, d.class_id, d.tracker_id):
            tid = int(tid)
            bbox = tuple(map(float, bbox))
            foot = foot_point(bbox)
            pt = TrackPoint(frame_idx, t, bbox, foot,
                            self.to_world(foot) if self.to_world else None,
                            _CLASSES[int(cid)], float(score), not self._edge_cropped(bbox))
            tr = self.tracks.setdefault(tid, Track(tid))
            tr.points.append(pt)
            tr.status = TrackStatus.ACTIVE
            updated.append(tr)

        # end tracks unseen for longer than max_age
        for tid, tr in list(self.tracks.items()):
            if t - tr.last.t > self.max_age_s:
                tr.status = TrackStatus.ENDED
                self._ended.append(self.tracks.pop(tid))
        return updated

    def finished(self) -> list[Track]:
        out, self._ended = self._ended, []
        return out

    def flush(self) -> list[Track]:
        for tr in self.tracks.values():
            tr.status = TrackStatus.ENDED
        out = self._ended + list(self.tracks.values())
        self._ended, self.tracks = [], {}
        return out
