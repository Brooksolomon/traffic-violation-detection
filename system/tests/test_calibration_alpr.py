import numpy as np

from tvd.alpr.fusion import RawRead, fuse
from tvd.alpr.grammar import layout_of, repair_unified, validate
from tvd.calibration import homography as h
from tvd.perception.signal import classify_roi
from tvd.core.types import SignalColor

from .helpers import REF


def test_homography_scale_ok():
    r = h.solve(REF)
    assert r.status == h.HStatus.OK
    assert r.reprojection_error_m < 1e-6
    np.testing.assert_allclose(h.apply(r.H, np.array([[250, 750]]))[0], [25, 75], atol=1e-6)


def test_four_points_not_validated():
    assert h.solve(REF[:4]).status == h.HStatus.NOT_VALIDATED


def test_collinear_points_disable_speed():
    pts = [{"img": [i * 10, 0], "world": [i, 0]} for i in range(6)]
    assert h.solve(pts).status == h.HStatus.SPEED_DISABLED


def test_bad_point_detected_by_errors():
    bad = [dict(p) for p in REF]
    bad[4] = {"img": [500, 300], "world": [80.0, 30.0]}  # mistyped X (should be 50)
    assert h.solve(bad).status == h.HStatus.SPEED_DISABLED


def test_grammar():
    assert layout_of("ABC1234") == "unified"
    assert layout_of("AB1234") is None
    assert repair_unified("A8C12O4") == "ABC1204"
    assert validate("A8C 12O4") == ("ABC1204", "unified", False)


def test_legacy_grammar():
    assert layout_of("A12345") == "legacy" and layout_of("37065") == "legacy"
    assert validate("A31811A") == ("A31811", "legacy", False)   # stacked "AA" region read as A
    assert validate("NC36530A") == ("C36530", "legacy", False)
    assert validate("2B23972") == ("B23972", "legacy", False)   # circled code read as 2
    assert validate("A637") == ("A637", None, True)


def test_fusion_votes_per_character():
    reads = [RawRead("ABC1234", [0.9] * 7, 1, 150, 200),
             RawRead("ABC1284", [0.6] * 7, 2, 150, 200),
             RawRead("ABC1234", [0.8] * 7, 3, 150, 200)]
    r = fuse(reads)
    assert r.text == "ABC1234" and r.layout == "unified"


def _lamp(bgr):
    img = np.full((60, 20, 3), 20, np.uint8)
    img[5:20, 5:15] = bgr
    return img


def test_signal_colours():
    assert classify_roi(_lamp((0, 0, 255)), 40) == SignalColor.RED
    assert classify_roi(_lamp((0, 255, 0)), 40) == SignalColor.GREEN
    assert classify_roi(np.full((60, 20, 3), 30, np.uint8), 40) == SignalColor.UNKNOWN
