"""Illegal stopping / parking (SDD 3.10, FR-035): a vehicle stands still inside a no-stopping zone.

The calibration draws the zone (for example a yellow box junction) and how long a vehicle may
stand in it (`dwell_s`). Each vehicle in a zone accumulates stationary time; once that reaches
the limit it is flagged, and the flag's `total_dwell_s` keeps growing until the vehicle leaves.

"Stationary" = slower than a threshold over the last `stop_window_s`: metres per second where
the camera has a homography, box-widths per second where it does not.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from tvd.calibration.model import CalibrationModel, Zone
from tvd.core.geometry import norm, sub
from tvd.core.types import (BBox, Candidate, FrameContext, SignalColor, Track, TrackPoint, VehicleClass,
                            ViolationType)

from .base import ViolationDetector


def iou(a: BBox, b: BBox) -> float:
    """Overlap of two boxes, 0 (apart) to 1 (identical)."""
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


@dataclass
class _Episode:
    """One vehicle's current stop inside a zone."""
    zone: Optional[str] = None
    t_start: Optional[float] = None
    idx_start: int = 0
    stationary_s: float = 0.0
    moving_s: float = 0.0   # time since it last stood still; a brief creep does not end the stop
    last_t: Optional[float] = None
    cand: Optional[Candidate] = None  # the flag already raised, so its total stop time can keep growing

    def restart(self, zone: str, p: TrackPoint) -> None:
        self.zone, self.t_start, self.idx_start = zone, p.t, p.idx
        self.stationary_s, self.cand = 0.0, None

    def clear(self) -> None:
        self.zone, self.t_start, self.stationary_s, self.cand = None, None, 0.0, None


class IllegalStopDetector(ViolationDetector):
    EXCLUDED = {VehicleClass.PEDESTRIAN, VehicleClass.HANDCART}
    CREEP_TOLERANCE_S = 1.0  # movement shorter than this inside the zone does not reset the stop

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.ep: dict[int, _Episode] = {}
        self._lost: list[tuple[float, Track, _Episode]] = []  # for position-based re-id

    def update(self, tracks: list[Track], ctx: FrameContext) -> list[Candidate]:
        cal = ctx.calibration
        out = []
        red = ctx.signal is not None and ctx.signal.state == SignalColor.RED
        for tr in tracks:
            if tr.cls in self.EXCLUDED:
                continue
            if tr.id not in self.ep:
                self.ep[tr.id] = self._try_merge(tr) or _Episode()
            ep = self.ep[tr.id]
            p = tr.last
            dt = 0.0 if ep.last_t is None else p.t - ep.last_t
            ep.last_t = p.t

            zone = self._zone_of(p, cal)
            if zone is None or not self._is_stationary(tr):
                ep.moving_s += dt
                if zone is None or ep.moving_s > self.CREEP_TOLERANCE_S:
                    ep.clear()
                continue

            if ep.t_start is None or ep.zone != zone.id:
                ep.restart(zone.id, p)
            ep.moving_s = 0.0
            if not (zone.signal_gated and red):  # waiting at a red light in a gated zone is allowed
                ep.stationary_s += dt
            if ep.cand is not None:  # already flagged and still stopped: keep the full duration
                ep.cand.measurement["total_dwell_s"] = round(ep.stationary_s, 1)
            elif ep.stationary_s >= zone.dwell_s:
                ep.cand = Candidate(
                    ViolationType.ILLEGAL_STOP, tr.id, ep.idx_start, p.idx,
                    {"dwell_s": round(ep.stationary_s, 1), "zone": zone.id,
                     "threshold_s": zone.dwell_s, "total_dwell_s": round(ep.stationary_s, 1)},
                    confidence=p.score, start_t=ep.t_start, end_t=p.t)
                out.append(ep.cand)
        return out

    def _zone_of(self, p: TrackPoint, cal: CalibrationModel) -> Optional[Zone]:
        """The no-stopping zone the vehicle stands in. The bottom-centre of the box is the very edge
        of the vehicle, so a point slightly inside it is tried too (a bumper on the zone's edge)."""
        zone = cal.zone_at(p.foot, cal.restricted)
        if zone is None:
            x1, y1, x2, y2 = p.bbox
            inside = ((x1 + x2) / 2, y2 - self.cfg.stop_foot_inset_frac * (y2 - y1))
            zone = cal.zone_at(inside, cal.restricted)
        return zone

    def _is_stationary(self, tr: Track) -> bool:
        v = self._speed(tr)
        limit = self.cfg.stop_eps_mps if tr.last.world is not None else self.cfg.stop_eps_boxw_per_s
        return v is not None and v < limit

    def _speed(self, tr: Track) -> Optional[float]:
        """Speed over the last stop_window_s, in m/s (with H) or box-widths/s (without)."""
        p = tr.last
        for q in reversed(tr.points[:-1]):
            if p.t - q.t >= self.cfg.stop_window_s:
                dt = p.t - q.t
                if p.world is not None and q.world is not None:
                    return norm(sub(p.world, q.world)) / dt
                bw = max(1.0, p.bbox[2] - p.bbox[0])
                return norm(sub(p.foot, q.foot)) / bw / dt
        return None

    def _try_merge(self, tr: Track) -> Optional[_Episode]:
        """A stationary vehicle that lost its track and re-appears with a new id (SDD 3.10)."""
        p = tr.last
        keep = []
        found = None
        for t_lost, old, ep in self._lost:
            if p.t - t_lost > self.cfg.stop_merge_gap_s:
                continue
            if found is None and old.cls == tr.cls and iou(old.last.bbox, p.bbox) > self.cfg.stop_merge_iou:
                found = ep
                continue
            keep.append((t_lost, old, ep))
        self._lost = keep
        return found

    def on_track_end(self, track: Track, ctx) -> list[Candidate]:
        ep = self.ep.pop(track.id, None)
        if ep and ep.t_start is not None:
            self._lost.append((track.last.t, track, ep))
        return []
