"""Illegal turn (SDD 3.8, FR-032): a vehicle leaves the junction by an exit its lane does not allow.

The calibration draws entry zones (where a lane meets the junction), exit zones (the ways out) and,
per lane, the permitted (entry, exit) pairs. A vehicle is followed from the first entry zone it
touches to the first exit zone it reaches; if that pair is not permitted for its lane, it is flagged.
Example: a right-turn-only lane whose vehicle continues into the roundabout.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from tvd.core.types import Candidate, FrameContext, Track, ViolationType

from .base import ViolationDetector


@dataclass
class _Movement:
    """Where one vehicle entered the junction; complete once it has reached an exit."""
    entry: Optional[str] = None
    entry_idx: int = 0
    entry_t: float = 0.0
    entry_lane: Optional[str] = None
    done: bool = False


class IllegalTurnDetector(ViolationDetector):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.movements: dict[int, _Movement] = {}
        self.track_quality_failures = 0  # vehicles that entered but were lost before any exit

    def update(self, tracks: list[Track], ctx: FrameContext) -> list[Candidate]:
        cal = ctx.calibration
        out: list[Candidate] = []
        for tr in tracks:
            if not tr.cls.is_vehicle:
                continue
            mv = self.movements.setdefault(tr.id, _Movement())
            if mv.done:
                continue
            p = tr.last
            if mv.entry is None:
                zone = cal.zone_at(p.foot, cal.entry_zones)
                if zone is not None:
                    lane = cal.lane_of(p.foot)
                    mv.entry, mv.entry_idx, mv.entry_t = zone.id, p.idx, p.t
                    mv.entry_lane = lane.id if lane else None
                continue
            exit_zone = cal.zone_at(p.foot, cal.exit_zones)
            if exit_zone is None:
                continue
            mv.done = True
            lane = next((l for l in cal.lanes if l.id == mv.entry_lane), None)
            permitted = lane.permitted if lane else set()
            if permitted and (mv.entry, exit_zone.id) not in permitted:
                out.append(Candidate(
                    ViolationType.ILLEGAL_TURN, tr.id, mv.entry_idx, p.idx,
                    {"entry": mv.entry, "exit": exit_zone.id, "lane": mv.entry_lane},
                    confidence=p.score, start_t=mv.entry_t, end_t=p.t))
        return out

    def on_track_end(self, track: Track, ctx) -> list[Candidate]:
        mv = self.movements.pop(track.id, None)
        if mv and mv.entry is not None and not mv.done:
            self.track_quality_failures += 1
        return []
