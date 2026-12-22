"""Violation detector plugin interface (SDD 6.2)."""
from __future__ import annotations

from abc import ABC, abstractmethod

from tvd.core.config import Config, DEFAULT
from tvd.core.types import Candidate, FrameContext, Track


class ViolationDetector(ABC):
    def __init__(self, cfg: Config = DEFAULT):
        self.cfg = cfg

    @abstractmethod
    def update(self, tracks: list[Track], ctx: FrameContext) -> list[Candidate]:
        """Called once per processed frame with the tracks updated in that frame."""

    def on_track_end(self, track: Track, ctx: FrameContext | None) -> list[Candidate]:
        return []

    def finalize(self) -> list[Candidate]:
        return []
