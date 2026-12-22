"""Red-light running (SDD 3.7, FR-030).

A crossing is not reported at once. The foot point (bottom-centre of the box) of a vehicle
that is *stopped* at the line can jump across it when a nearer vehicle hides the lower part
of its box. So a crossing stays pending for `red_confirm_post_s` and is reported only if
  1. the foot point is still beyond the line at the end of that time (a jitter comes back), and
  2. the vehicle really moved: the top-centre of its box (not affected by a hidden bottom
     edge) travelled at least `red_min_travel_boxw` box widths. The threshold is low because
     a vehicle driving away from the camera covers few pixels while its box shrinks.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from tvd.core.geometry import dot, sub
from tvd.calibration.model import StopLine
from tvd.core.types import Candidate, FrameContext, SignalColor, Track, TrackPoint, ViolationType

from .base import ViolationDetector


@dataclass
class _Pending:
    cand: Candidate
    track: Track
    cross_t: float
    line: StopLine


def _beyond(line: StopLine, pt) -> float:
    """Signed distance (px) of pt from the stop line, positive on the far side in travel direction."""
    (ax, ay), (bx, by) = line.pts
    nx, ny = -(by - ay), bx - ax
    if nx * line.travel_dir[0] + ny * line.travel_dir[1] < 0:
        nx, ny = -nx, -ny
    return ((pt[0] - ax) * nx + (pt[1] - ay) * ny) / ((nx * nx + ny * ny) ** 0.5 or 1.0)


def _top_centre(pts: list[TrackPoint]) -> tuple[float, float]:
    return (median((p.bbox[0] + p.bbox[2]) / 2 for p in pts), median(p.bbox[1] for p in pts))


class RedLightDetector(ViolationDetector):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._pending: dict[int, _Pending] = {}

    def _moved_through(self, pend: _Pending) -> bool:
        """True if the vehicle kept moving past the line (see module docstring)."""
        cfg, t0 = self.cfg, pend.cross_t
        pts = pend.track.points
        pre = [p for p in pts if t0 - cfg.red_confirm_pre_s <= p.t <= t0]
        post = [p for p in pts if t0 < p.t <= t0 + cfg.red_confirm_post_s]
        if not pre or not post:
            return False
        post = post[-max(1, len(post) // 3):]  # where it had got to by the end of the window
        if median(_beyond(pend.line, p.foot) for p in post) <= 0:
            return False  # foot point came back: it never really crossed
        (x0, y0), (x1, y1) = _top_centre(pre), _top_centre(post)
        width = median(p.bbox[2] - p.bbox[0] for p in pre)
        return ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 >= cfg.red_min_travel_boxw * width

    def _settle(self, track_id: int) -> list[Candidate]:
        pend = self._pending.pop(track_id, None)
        return [pend.cand] if pend and self._moved_through(pend) else []

    def update(self, tracks: list[Track], ctx: FrameContext) -> list[Candidate]:
        out: list[Candidate] = []
        for tr in tracks:  # confirm or drop crossings whose observation window has passed
            pend = self._pending.get(tr.id)
            if pend and tr.last.t - pend.cross_t >= self.cfg.red_confirm_post_s:
                out += self._settle(tr.id)

        sig = ctx.signal
        cal = ctx.calibration
        if sig is None or sig.state != SignalColor.RED or not sig.red_start_known:
            return out
        for tr in tracks:
            if len(tr.points) < 2 or not tr.cls.is_vehicle or tr.id in self._pending:
                continue
            p0, p1 = tr.points[-2], tr.points[-1]
            line = cal.crossed_stop_line(p0.foot, p1.foot)
            if line is None:
                continue
            if cal.signal_governs and line.id not in cal.signal_governs:
                continue
            lane = cal.lane_of(p0.foot)
            if line.lanes and lane is not None and lane.id not in line.lanes:
                continue
            if dot(sub(p1.foot, p0.foot), line.travel_dir) <= 0:
                continue  # crossing against direction of travel
            elapsed = p1.t - sig.since_t
            if elapsed < self.cfg.red_grace_s:
                continue
            cand = Candidate(
                ViolationType.RED_LIGHT, tr.id, p0.idx, p1.idx,
                {"signal_red_elapsed_s": round(elapsed, 3), "stop_line": line.id,
                 "lane": lane.id if lane else None},
                confidence=min(p1.score, min(1.0, (elapsed - self.cfg.red_grace_s) / 2.0 + 0.5)),
                start_t=p0.t, end_t=p1.t,
            )
            self._pending[tr.id] = _Pending(cand, tr, p1.t, line)
        return out

    def on_track_end(self, track: Track, ctx: FrameContext | None) -> list[Candidate]:
        return self._settle(track.id)

    def finalize(self) -> list[Candidate]:
        out: list[Candidate] = []
        for tid in list(self._pending):
            out += self._settle(tid)
        return out
