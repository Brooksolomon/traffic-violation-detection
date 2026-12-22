"""Speed screening (SDD 3.9, FR-033, FR-034). Screening estimate only, never enforcement.

With online footage there is no surveyed ground truth: calibrate the homography from known
lane-marking dimensions and report results as screening estimates with uncertainty U.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from tvd.core.geometry import crossing_fraction, norm, sub
from tvd.core.types import Candidate, FrameContext, Track, TrackPoint, ViolationType

from .base import ViolationDetector


@dataclass
class _SpeedState:
    t_entry: Optional[float] = None
    idx_entry: int = 0
    entry_world: Optional[tuple] = None
    pts: list[TrackPoint] = field(default_factory=list)
    done: bool = False


def _interp(a: TrackPoint, b: TrackPoint, s: float):
    t = a.t + s * (b.t - a.t)
    w = (a.world[0] + s * (b.world[0] - a.world[0]), a.world[1] + s * (b.world[1] - a.world[1]))
    return t, w


class SpeedScreener(ViolationDetector):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.state: dict[int, _SpeedState] = {}

    def update(self, tracks: list[Track], ctx: FrameContext) -> list[Candidate]:
        cal = ctx.calibration
        sz = cal.speed_zone
        if sz is None or not cal.speed_enabled or ctx.fps_eff < self.cfg.speed_min_fps:
            return []
        out = []
        for tr in tracks:
            if len(tr.points) < 2 or not tr.cls.is_vehicle:
                continue
            st = self.state.setdefault(tr.id, _SpeedState())
            if st.done:
                continue
            a, b = tr.points[-2], tr.points[-1]
            if a.world is None or b.world is None:
                continue
            if st.t_entry is not None and (b.t - a.t) > self.cfg.speed_max_gap_s:
                st.done = True  # gap too long, unreliable
                continue
            if st.t_entry is None:
                s = crossing_fraction(a.foot, b.foot, *sz.entry_line)
                if s is not None:
                    st.t_entry, st.entry_world = _interp(a, b, s)
                    st.idx_entry = a.idx
                    st.pts = [b]
                continue
            if b.reliable:
                st.pts.append(b)
            s = crossing_fraction(a.foot, b.foot, *sz.exit_line)
            if s is None:
                continue
            st.done = True
            t_exit, exit_world = _interp(a, b, s)
            path = [st.entry_world] + [p.world for p in st.pts[:-1]] + [exit_world]
            d = sum(norm(sub(path[i + 1], path[i])) for i in range(len(path) - 1))
            dt = t_exit - st.t_entry
            if dt <= 0 or d <= 0:
                continue
            v = 3.6 * d / dt
            N = max(1, b.idx - st.idx_entry)
            sigma = self.cfg.speed_sigma_pos_m
            U = v * math.sqrt((sigma * math.sqrt(2) / d) ** 2 + (1 / N) ** 2)
            v_win = self._window_speed(st.pts)
            unstable = v_win is not None and abs(v - v_win) > 3.0
            if v - U > sz.limit_kmh + sz.margin_kmh:
                out.append(Candidate(
                    ViolationType.SPEEDING_SCREENING, tr.id, st.idx_entry, b.idx,
                    {"v_kmh": round(v, 1), "U_kmh": round(U, 1), "limit_kmh": sz.limit_kmh,
                     "margin_kmh": sz.margin_kmh, "unstable": unstable, "screening_only": True,
                     "path_m": round(d, 2)},
                    confidence=min(1.0, (v - U - sz.limit_kmh - sz.margin_kmh) / 10 + 0.5),
                    start_t=st.t_entry, end_t=t_exit))
        return out

    @staticmethod
    def _window_speed(pts: list[TrackPoint], win_s: float = 0.5) -> Optional[float]:
        speeds = []
        j = 0
        for i in range(len(pts)):
            while j < i and pts[i].t - pts[j].t > win_s:
                j += 1
            if j < i and pts[i].t - pts[j].t >= win_s * 0.8:
                speeds.append(3.6 * norm(sub(pts[i].world, pts[j].world)) / (pts[i].t - pts[j].t))
        if not speeds:
            return None
        speeds.sort()
        return speeds[len(speeds) // 2]

    def on_track_end(self, track, ctx):
        self.state.pop(track.id, None)
        return []
