"""Merge repeated candidates of the same type and track (SDD 3.13, FR-038)."""
from __future__ import annotations

from tvd.core.config import Config, DEFAULT
from tvd.core.types import Candidate


class Deduplicator:
    def __init__(self, cfg: Config = DEFAULT):
        self.cfg = cfg
        self.open: dict[tuple, Candidate] = {}
        self.done: list[Candidate] = []

    def add(self, c: Candidate) -> None:
        key = (c.type, c.track_id)
        prev = self.open.get(key)
        if prev is not None and c.start_t - prev.end_t <= self.cfg.dedup_gap_s:
            prev.start_idx = min(prev.start_idx, c.start_idx)
            prev.end_idx = max(prev.end_idx, c.end_idx)
            prev.start_t = min(prev.start_t, c.start_t)
            prev.end_t = max(prev.end_t, c.end_t)
            if c.confidence > prev.confidence:
                prev.measurement, prev.confidence = c.measurement, c.confidence
            return
        if prev is not None:
            self.done.append(prev)
        self.open[key] = c

    def ready(self, now_t: float) -> list[Candidate]:
        """Pop candidates that can no longer be merged with anything new."""
        out, self.done = self.done, []
        for k, c in list(self.open.items()):
            if now_t - c.end_t > self.cfg.dedup_gap_s:
                out.append(self.open.pop(k))
        return out

    def flush(self) -> list[Candidate]:
        out = self.done + list(self.open.values())
        self.done, self.open = [], {}
        return out


def merge_wrong_way(candidates: list[Candidate], gap_s: float) -> list[Candidate]:
    """One wrong-way vehicle can be followed as several short tracks (a broken track, or a motion
    blob that splits), and each of them fires. Wrong-way candidates in the same lane whose time
    windows lie within gap_s of each other are one event: the earliest is kept and the others'
    track ids are recorded in measurement["merged_tracks"]."""
    ww = sorted((c for c in candidates if c.measurement.get("variant") == "wrong_way"),
                key=lambda c: c.start_t)
    drop: set[int] = set()
    last: dict[str, tuple[Candidate, float]] = {}  # lane -> (kept candidate, end of its event)
    for c in ww:
        lane = c.measurement.get("lane")
        prev = last.get(lane)
        if prev is not None and c.start_t - prev[1] <= gap_s:
            kept = prev[0]
            kept.measurement.setdefault("merged_tracks", []).append(c.track_id)
            last[lane] = (kept, max(prev[1], c.end_t))
            drop.add(id(c))
        else:
            last[lane] = (c, c.end_t)
    return [c for c in candidates if id(c) not in drop]
