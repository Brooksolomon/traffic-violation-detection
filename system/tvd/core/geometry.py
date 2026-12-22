"""Small 2-D geometry helpers used by the violation rules."""
from __future__ import annotations

import math

from shapely.geometry import Point as SPoint, Polygon

from .types import Point


def _orient(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(p1: Point, p2: Point, q1: Point, q2: Point) -> bool:
    """True if segment p1-p2 properly crosses or touches segment q1-q2."""
    d1, d2 = _orient(q1, q2, p1), _orient(q1, q2, p2)
    d3, d4 = _orient(p1, p2, q1), _orient(p1, p2, q2)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 != 0 and d2 != 0:
        return True

    def on_seg(a, b, c):
        return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])

    return (d1 == 0 and on_seg(q1, q2, p1)) or (d2 == 0 and on_seg(q1, q2, p2)) or \
           (d3 == 0 and on_seg(p1, p2, q1)) or (d4 == 0 and on_seg(p1, p2, q2))


def crossing_fraction(p1: Point, p2: Point, q1: Point, q2: Point) -> float | None:
    """Fraction s in [0,1] along p1->p2 where it crosses line q1-q2, or None."""
    rx, ry = p2[0] - p1[0], p2[1] - p1[1]
    sx, sy = q2[0] - q1[0], q2[1] - q1[1]
    den = rx * sy - ry * sx
    if den == 0:
        return None
    s = ((q1[0] - p1[0]) * sy - (q1[1] - p1[1]) * sx) / den
    u = ((q1[0] - p1[0]) * ry - (q1[1] - p1[1]) * rx) / den
    if 0 <= s <= 1 and 0 <= u <= 1:
        return s
    return None


def dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1])


def norm(a: Point) -> float:
    return math.hypot(a[0], a[1])


def angle_deg(a: Point, b: Point) -> float:
    na, nb = norm(a), norm(b)
    if na == 0 or nb == 0:
        return 0.0
    c = max(-1.0, min(1.0, dot(a, b) / (na * nb)))
    return math.degrees(math.acos(c))


def point_in_polygon(pt: Point, polygon: list[Point] | Polygon) -> bool:
    poly = polygon if isinstance(polygon, Polygon) else Polygon(polygon)
    return poly.covers(SPoint(pt))


def foot_point(bbox) -> Point:
    x1, _, x2, y2 = bbox
    return ((x1 + x2) / 2.0, float(y2))
