"""Calibration geometry document (SDD 5.3) and queries used by the rules."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
from shapely.geometry import Polygon

from tvd.core.geometry import crossing_fraction, point_in_polygon
from tvd.core.types import Point

from . import homography as hmod


@dataclass
class StopLine:
    id: str
    pts: tuple[Point, Point]
    travel_dir: Point
    lanes: list[str]
    exempt_movements: list = field(default_factory=list)


@dataclass
class Lane:
    id: str
    polygon: Polygon
    direction: Optional[Point]
    permitted: set[tuple[str, str]]
    one_way: bool = False


@dataclass
class Zone:
    id: str
    polygon: Polygon
    dwell_s: float = 60.0
    signal_gated: bool = False


@dataclass
class SpeedZone:
    polygon: Polygon
    entry_line: tuple[Point, Point]
    exit_line: tuple[Point, Point]
    limit_kmh: float
    margin_kmh: float = 5.0


class CalibrationModel:
    def __init__(self, doc: dict, version: int = 1):
        self.doc = doc
        self.version = version
        self.frame_size = tuple(doc.get("frame_size", (1920, 1080)))
        self.stop_lines = [
            StopLine(s["id"], (tuple(s["pts"][0]), tuple(s["pts"][1])), tuple(s["travel_dir"]),
                     s.get("lanes", []), s.get("exempt_movements", []))
            for s in doc.get("stop_lines", [])
        ]
        self.lanes = [
            Lane(l["id"], Polygon(l["polygon"]), tuple(l["direction"]) if l.get("direction") else None,
                 {tuple(m) for m in l.get("permitted", [])}, l.get("one_way", False))
            for l in doc.get("lanes", [])
        ]
        self.entry_zones = [Zone(z["id"], Polygon(z["polygon"])) for z in doc.get("entry_zones", [])]
        self.exit_zones = [Zone(z["id"], Polygon(z["polygon"])) for z in doc.get("exit_zones", [])]
        self.restricted = [
            Zone(z["id"], Polygon(z["polygon"]), z.get("dwell_s", 60.0), z.get("signal_gated", False))
            for z in doc.get("restricted", [])
        ]
        sr = doc.get("signal_roi")
        self.signal_roi: Optional[np.ndarray] = np.array(sr["polygon"], dtype=np.int32) if sr else None
        self.signal_governs: list[str] = sr.get("governs", []) if sr else []
        self.signal_hues: Optional[dict] = sr.get("hues") if sr else None
        self.signal_min_sat: Optional[int] = sr.get("min_sat") if sr else None
        sz = doc.get("speed_zone")
        self.speed_zone = SpeedZone(Polygon(sz["polygon"]), tuple(map(tuple, sz["entry_line"])),
                                    tuple(map(tuple, sz["exit_line"])), sz["limit_kmh"],
                                    sz.get("margin_kmh", 5.0)) if sz else None

        self.h_result = hmod.solve(doc.get("reference_points", []))
        self.H = self.h_result.H

    # --- queries -----------------------------------------------------------
    @property
    def speed_enabled(self) -> bool:
        return self.H is not None and self.h_result.status != hmod.HStatus.SPEED_DISABLED

    def to_world(self, pt: Point) -> Optional[Point]:
        if self.H is None:
            return None
        X, Y = hmod.apply(self.H, np.array([pt]))[0]
        return (float(X), float(Y))

    def lane_of(self, pt: Point) -> Optional[Lane]:
        for lane in self.lanes:
            if point_in_polygon(pt, lane.polygon):
                return lane
        return None

    def zone_at(self, pt: Point, zones: list[Zone]) -> Optional[Zone]:
        for z in zones:
            if point_in_polygon(pt, z.polygon):
                return z
        return None

    def crossed_stop_line(self, p1: Point, p2: Point) -> Optional[StopLine]:
        # half-open (0, 1]: a point lying exactly on the line counts once, not twice
        for s in self.stop_lines:
            f = crossing_fraction(p1, p2, s.pts[0], s.pts[1])
            if f is not None and f > 0:
                return s
        return None

    def validate(self) -> hmod.HomographyResult:
        return self.h_result

    # --- io ----------------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path) -> "CalibrationModel":
        doc = json.loads(Path(path).read_text())
        return cls(doc, version=doc.get("version", 1))
