"""Core pipeline types (SDD 3.1)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import numpy as np

Point = tuple[float, float]
BBox = tuple[float, float, float, float]  # x1, y1, x2, y2 (pixels)


class VehicleClass(str, Enum):
    PRIVATE_CAR = "private_car"
    MINIBUS_TAXI = "minibus_taxi"
    BUS = "bus"
    TRUCK = "truck"
    BAJAJ = "bajaj"
    MOTORCYCLE = "motorcycle"
    BICYCLE = "bicycle"
    HANDCART = "handcart"
    PEDESTRIAN = "pedestrian"

    @property
    def is_vehicle(self) -> bool:
        return self not in (VehicleClass.PEDESTRIAN,)


class SignalColor(str, Enum):
    RED = "RED"
    AMBER = "AMBER"
    GREEN = "GREEN"
    UNKNOWN = "UNKNOWN"


class ViolationType(str, Enum):
    RED_LIGHT = "RED_LIGHT"
    ILLEGAL_TURN = "ILLEGAL_TURN"
    SPEEDING_SCREENING = "SPEEDING_SCREENING"
    ILLEGAL_STOP = "ILLEGAL_STOP"


class TrackStatus(str, Enum):
    ACTIVE = "active"
    LOST = "lost"
    ENDED = "ended"


@dataclass
class Frame:
    idx: int
    t: float  # seconds, from container timestamps (never wall clock)
    image: np.ndarray


@dataclass
class Detection:
    bbox: BBox
    cls: VehicleClass
    score: float


@dataclass
class TrackPoint:
    idx: int
    t: float
    bbox: BBox
    foot: Point  # bottom-centre, pixels
    world: Optional[Point]  # road plane, metres (None without homography)
    cls: VehicleClass
    score: float
    reliable: bool = True  # False when the box is cropped at the frame edge


@dataclass
class Track:
    id: int
    points: list[TrackPoint] = field(default_factory=list)
    status: TrackStatus = TrackStatus.ACTIVE

    @property
    def last(self) -> TrackPoint:
        return self.points[-1]

    @property
    def cls(self) -> VehicleClass:
        # majority class over the track, robust to per-frame flicker
        counts: dict[VehicleClass, int] = {}
        for p in self.points:
            counts[p.cls] = counts.get(p.cls, 0) + 1
        return max(counts, key=counts.get)


@dataclass
class SignalState:
    idx: int
    t: float
    state: SignalColor
    since_t: float
    red_start_known: bool


@dataclass
class Candidate:
    type: ViolationType
    track_id: int
    start_idx: int
    end_idx: int
    measurement: dict
    confidence: float = 1.0
    start_t: float = 0.0
    end_t: float = 0.0


@dataclass
class FrameContext:
    frame: Frame
    calibration: "CalibrationModel"  # noqa: F821
    signal: Optional[SignalState]
    fps_eff: float


@dataclass
class PlateRead:
    text: str
    layout: str  # unified | legacy | unknown
    color_class: Optional[str]
    char_conf: list[float]
    partial: bool
    best_frame_idx: int
