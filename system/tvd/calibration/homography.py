"""Homography solve and validation (SDD 3.3, FR-012, FR-013)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import cv2
import numpy as np


class HStatus(str, Enum):
    OK = "OK"
    NOT_VALIDATED = "NOT_VALIDATED"   # 4 points: exact fit, cannot be checked
    SPEED_DISABLED = "SPEED_DISABLED"


@dataclass
class HomographyResult:
    H: np.ndarray | None
    status: HStatus
    reprojection_error_m: float | None = None
    loo_error_m: float | None = None
    warnings: list[str] = field(default_factory=list)


def _fit(img: np.ndarray, world: np.ndarray) -> np.ndarray:
    method = cv2.RANSAC if len(img) >= 8 else 0
    H, _ = cv2.findHomography(img, world, method, 0.3)
    if H is None:
        raise ValueError("homography fit failed (degenerate points?)")
    return H


def apply(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    pts = np.asarray(pts, dtype=np.float64).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(pts, H).reshape(-1, 2)


def _degenerate(world: np.ndarray, img: np.ndarray) -> bool:
    c = world - world.mean(axis=0)
    s = np.linalg.svd(c, compute_uv=False)
    if s[0] == 0 or s[1] / s[0] < 0.05:
        return True
    n = len(img)
    if n > 5:
        return False  # with more points a collinear triple is harmless; the SVD test covers the set
    for i in range(n):
        for j in range(i + 1, n):
            for k in range(j + 1, n):
                a, b = img[j] - img[i], img[k] - img[i]
                na, nb = np.linalg.norm(a), np.linalg.norm(b)
                if na == 0 or nb == 0:
                    return True
                ang = np.degrees(np.arccos(np.clip(abs(a @ b) / (na * nb), -1, 1)))
                if ang < 2.0:
                    return True
    return False


def solve(reference_points: list[dict], max_error_m: float = 0.3) -> HomographyResult:
    """reference_points: [{"img":[u,v], "world":[X,Y]}, ...] (metres)."""
    if len(reference_points) < 4:
        return HomographyResult(None, HStatus.SPEED_DISABLED, warnings=["need >= 4 reference points"])
    img = np.array([p["img"] for p in reference_points], dtype=np.float64)
    world = np.array([p["world"] for p in reference_points], dtype=np.float64)

    if _degenerate(world, img):
        return HomographyResult(None, HStatus.SPEED_DISABLED, warnings=["points nearly collinear"])

    H = _fit(img, world)
    if len(img) == 4:
        return HomographyResult(H, HStatus.NOT_VALIDATED,
                                warnings=["4-point fit is exact and cannot be validated; add >= 6 points"])

    reproj = float(np.mean(np.linalg.norm(apply(H, img) - world, axis=1)))
    loo = None
    if len(img) >= 5:
        errs = []
        for i in range(len(img)):
            mask = np.arange(len(img)) != i
            try:
                Hi = _fit(img[mask], world[mask])
            except ValueError:
                continue
            errs.append(np.linalg.norm(apply(Hi, img[i:i + 1])[0] - world[i]))
        loo = float(np.mean(errs)) if errs else None

    worst = max(reproj, loo or 0.0)
    status = HStatus.OK if worst <= max_error_m else HStatus.SPEED_DISABLED
    warnings = [] if status == HStatus.OK else [f"error {worst:.2f} m exceeds {max_error_m} m"]
    return HomographyResult(H, status, reproj, loo, warnings)
