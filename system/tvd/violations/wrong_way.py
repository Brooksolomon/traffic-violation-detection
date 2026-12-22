"""Wrong-way driving (SDD 3.8, FR-032): a vehicle moves against the direction of a one-way lane.

The calibration draws the lane and its legal direction. The vehicle's heading is taken over a
path long enough to be meaningful (a short path is mostly box jitter). It is flagged when that
heading differs from the lane direction by more than `wrong_way_angle_deg` for at least
`wrong_way_min_time_s`. Reported as an ILLEGAL_TURN candidate with variant "wrong_way".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from tvd.core.geometry import angle_deg, norm, sub
from tvd.core.types import Candidate, FrameContext, Point, Track, ViolationType

from .base import ViolationDetector


@dataclass
class _Heading:
    against_since_t: Optional[float] = None  # when the vehicle started heading against the lane
    flagged: bool = False


class WrongWayDetector(ViolationDetector):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.state: dict[int, _Heading] = {}

    def update(self, tracks: list[Track], ctx: FrameContext) -> list[Candidate]:
        out: list[Candidate] = []
        for tr in tracks:
            if tr.cls.is_vehicle:
                out += self._check(tr, self.state.setdefault(tr.id, _Heading()), ctx)
        return out

    def _check(self, tr: Track, st: _Heading, ctx: FrameContext) -> list[Candidate]:
        if st.flagged:
            return []
        cal = ctx.calibration
        p = tr.last
        lane = cal.lane_of(p.foot)
        if lane is None or not lane.one_way or lane.direction is None:
            st.against_since_t = None
            return []

        # Road-plane metres when the camera has a homography, else pixels scaled by box width.
        use_world = p.world is not None
        box_w = p.bbox[2] - p.bbox[0]
        min_path = self.cfg.wrong_way_min_path_m if use_world else self.cfg.wrong_way_min_path_px_per_boxw * box_w
        here = p.world if use_world else p.foot
        start = self._path_start(tr, here, min_path, use_world)
        if start is None:
            return []  # not followed far enough yet
        heading = sub(here, start)

        lane_dir = lane.direction
        if use_world:  # the lane direction is drawn in the image: map it to the road plane
            a = cal.to_world(p.foot)
            b = cal.to_world((p.foot[0] + lane_dir[0], p.foot[1] + lane_dir[1]))
            lane_dir = sub(b, a) if a and b else lane_dir

        diff = angle_deg(heading, lane_dir)
        if diff <= self.cfg.wrong_way_angle_deg:
            st.against_since_t = None
            return []
        if st.against_since_t is None:
            st.against_since_t = p.t
            return []
        if p.t - st.against_since_t < self.cfg.wrong_way_min_time_s:
            return []
        st.flagged = True
        return [Candidate(ViolationType.ILLEGAL_TURN, tr.id, tr.points[0].idx, p.idx,
                          {"variant": "wrong_way", "lane": lane.id, "heading_diff_deg": round(diff, 1)},
                          confidence=p.score, start_t=st.against_since_t, end_t=p.t)]

    @staticmethod
    def _path_start(tr: Track, here: Point, min_path: float, use_world: bool) -> Optional[Point]:
        """The most recent earlier position at least min_path away from the current one."""
        for q in reversed(tr.points[:-1]):
            pos = q.world if use_world else q.foot
            if pos is None:
                return None
            if norm(sub(here, pos)) >= min_path:
                return pos
        return None

    def on_track_end(self, track: Track, ctx) -> list[Candidate]:
        self.state.pop(track.id, None)
        return []
