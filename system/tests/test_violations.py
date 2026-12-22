from tvd.core.types import SignalColor, SignalState, ViolationType
from tvd.violations.dedup import Deduplicator
from tvd.violations.illegal_stop import IllegalStopDetector
from tvd.violations.red_light import RedLightDetector
from tvd.violations.speeding import SpeedScreener
from tvd.violations.illegal_turn import IllegalTurnDetector
from tvd.violations.wrong_way import WrongWayDetector

from .helpers import Sim, calib, red_since

# vehicle drives "up" the image (decreasing y) across a horizontal stop line at y=500
STOP = {"id": "SL1", "pts": [[300, 500], [700, 500]], "travel_dir": [0, -1], "lanes": []}
UP = [(500, 800 - 10 * i) for i in range(60)]  # crosses y=500 at i=30 (t=1.2 s)


def test_red_light_flags_crossing_during_red():
    cal = calib(stop_lines=[STOP], signal_roi={"polygon": [[0, 0], [5, 0], [5, 5]], "governs": ["SL1"]})
    out = Sim(cal).run(RedLightDetector(), UP, red_since(0.2))
    assert [c.type for c in out] == [ViolationType.RED_LIGHT]
    assert out[0].measurement["signal_red_elapsed_s"] >= 0.5


def test_red_light_ignores_stopped_vehicle_whose_box_bottom_is_hidden():
    # Queued at the line (foot at y=510). A nearer car then hides the lower part of the box,
    # so the foot point jumps to y=490, across the line, while the roof stays where it was.
    from tvd.core.types import Frame, FrameContext, Track, TrackPoint, VehicleClass
    from .helpers import BLANK
    cal = calib(stop_lines=[STOP])
    rule, tr, out = RedLightDetector(), Track(1), []
    for i in range(75):
        t, bottom = i / 25.0, (510 if i < 30 else 490)
        tr.points.append(TrackPoint(i, t, (480, 480, 520, bottom), (500, bottom), None,
                                    VehicleClass.PRIVATE_CAR, 0.9))
        out += rule.update([tr], FrameContext(Frame(i, t, BLANK), cal, red_since(0.0)(i, t), 25.0))
    out += rule.on_track_end(tr, None) + rule.finalize()
    assert out == []


def test_red_light_ignores_foot_point_that_jumps_over_the_line_and_back():
    # the box moves a little (a creeping queue) and its foot point flickers across the line
    # for 0.2 s, then returns to the near side
    from tvd.core.types import Frame, FrameContext, Track, TrackPoint, VehicleClass
    from .helpers import BLANK
    cal = calib(stop_lines=[STOP])
    rule, tr, out = RedLightDetector(), Track(1), []
    for i in range(75):
        t, x, bottom = i / 25.0, 500 + 0.4 * i, (490 if 30 <= i < 35 else 510)
        tr.points.append(TrackPoint(i, t, (x - 20, 480, x + 20, bottom), (x, bottom), None,
                                    VehicleClass.PRIVATE_CAR, 0.9))
        out += rule.update([tr], FrameContext(Frame(i, t, BLANK), cal, red_since(0.0)(i, t), 25.0))
    out += rule.on_track_end(tr, None) + rule.finalize()
    assert out == []


def test_red_light_respects_grace_period():
    cal = calib(stop_lines=[STOP])
    assert Sim(cal).run(RedLightDetector(), UP, red_since(1.0)) == []  # 0.2 s after red < 0.5 s


def test_red_light_ignores_green_and_unknown_red_start():
    cal = calib(stop_lines=[STOP])
    assert Sim(cal).run(RedLightDetector(), UP, red_since(99)) == []
    assert Sim(cal).run(RedLightDetector(), UP, red_since(0.0, known=False)) == []


def test_red_light_ignores_reverse_direction():
    cal = calib(stop_lines=[STOP])
    down = list(reversed(UP))
    assert Sim(cal).run(RedLightDetector(), down, red_since(0.0)) == []


def _box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


TURN_CAL = dict(
    lanes=[{"id": "L1", "polygon": _box(400, 600, 600, 1000), "direction": [0, -1],
            "permitted": [["A", "N"]]}],
    entry_zones=[{"id": "A", "polygon": _box(400, 700, 600, 800)}],
    exit_zones=[{"id": "N", "polygon": _box(400, 0, 600, 100)},
                {"id": "W", "polygon": _box(0, 400, 100, 600)}],
)


def test_turn_permitted_movement_not_flagged():
    path = [(500, 790 - 10 * i) for i in range(75)]  # straight north into N
    assert Sim(calib(**TURN_CAL)).run(IllegalTurnDetector(), path) == []


def test_turn_illegal_left_flagged():
    path = [(500, 790 - 10 * i) for i in range(30)] + [(500 - 15 * i, 500) for i in range(30)]
    out = Sim(calib(**TURN_CAL)).run(IllegalTurnDetector(), path)
    assert len(out) == 1 and out[0].measurement["exit"] == "W"


def test_wrong_way_on_one_way_lane():
    cal = calib(lanes=[{"id": "OW", "polygon": _box(0, 0, 1000, 1000), "direction": [0, -1],
                        "permitted": [], "one_way": True}])
    path = [(500, 100 + 5 * i) for i in range(100)]  # driving down, lane says up
    out = Sim(cal).run(WrongWayDetector(), path)
    assert len(out) == 1 and out[0].measurement["variant"] == "wrong_way"


SPEED_CAL = dict(speed_zone={"polygon": _box(300, 100, 700, 900), "entry_line": [[300, 800], [700, 800]],
                             "exit_line": [[300, 200], [700, 200]], "limit_kmh": 50, "margin_kmh": 5})


def test_speeding_flags_fast_vehicle():
    # 25 px/frame = 2.5 m/frame = 62.5 m/s = 225 km/h at 25 fps (clearly fast)
    path = [(500, 900 - 25 * i) for i in range(36)]
    out = Sim(calib(**SPEED_CAL)).run(SpeedScreener(), path)
    assert len(out) == 1
    v = out[0].measurement["v_kmh"]
    assert abs(v - 225) < 5 and out[0].measurement["screening_only"]


def test_speeding_ignores_legal_speed():
    # 4 px/frame = 0.4 m/frame = 36 km/h
    path = [(500, 900 - 4 * i) for i in range(200)]
    assert Sim(calib(**SPEED_CAL)).run(SpeedScreener(), path) == []


def test_speed_measured_accurately():
    # 6 px/frame = 0.6 m * 25 = 15 m/s = 54 km/h -> below limit+margin, measure via debug limit 10
    cal = calib(speed_zone={**SPEED_CAL["speed_zone"], "limit_kmh": 10})
    path = [(500, 900 - 6 * i) for i in range(140)]
    out = Sim(cal).run(SpeedScreener(), path)
    assert abs(out[0].measurement["v_kmh"] - 54.0) < 1.0


def test_illegal_stop_after_dwell():
    cal = calib(restricted=[{"id": "R1", "polygon": _box(400, 400, 600, 600), "dwell_s": 10}])
    path = [(500, 700 - 10 * i) for i in range(20)] + [(500, 510)] * (25 * 15)
    out = Sim(cal).run(IllegalStopDetector(), path)
    assert len(out) == 1 and out[0].measurement["zone"] == "R1"


def test_illegal_stop_records_full_stop_time():
    cal = calib(restricted=[{"id": "R1", "polygon": _box(400, 400, 600, 600), "dwell_s": 10}])
    path = [(500, 510)] * (25 * 20)
    out = Sim(cal).run(IllegalStopDetector(), path)
    assert len(out) == 1 and out[0].measurement["dwell_s"] <= 10.2
    assert out[0].measurement["total_dwell_s"] > 15


def test_illegal_stop_when_bumper_sits_on_the_zone_edge():
    """Car body inside the zone, bottom-centre a few pixels past its near edge."""
    cal = calib(restricted=[{"id": "R1", "polygon": _box(400, 400, 600, 600), "dwell_s": 10}])
    assert len(Sim(cal).run(IllegalStopDetector(), [(500, 603)] * (25 * 15))) == 1
    assert Sim(cal).run(IllegalStopDetector(), [(500, 680)] * (25 * 15)) == []  # waiting short of the zone


def test_short_stop_not_flagged():
    cal = calib(restricted=[{"id": "R1", "polygon": _box(400, 400, 600, 600), "dwell_s": 10}])
    path = [(500, 510)] * (25 * 5) + [(500, 510 - 10 * i) for i in range(30)]
    assert Sim(cal).run(IllegalStopDetector(), path) == []


def test_signal_gated_zone_pauses_during_red():
    cal = calib(restricted=[{"id": "Q", "polygon": _box(400, 400, 600, 600), "dwell_s": 10,
                             "signal_gated": True}])
    path = [(500, 510)] * (25 * 15)
    always_red = lambda i, t: SignalState(i, t, SignalColor.RED, 0.0, True)
    assert Sim(cal).run(IllegalStopDetector(), path, always_red) == []


def test_dedup_merges_close_candidates():
    from tvd.core.types import Candidate
    d = Deduplicator()
    d.add(Candidate(ViolationType.RED_LIGHT, 1, 10, 11, {}, 0.5, 1.0, 1.04))
    d.add(Candidate(ViolationType.RED_LIGHT, 1, 12, 13, {}, 0.8, 1.5, 1.54))
    d.add(Candidate(ViolationType.RED_LIGHT, 2, 12, 13, {}, 0.8, 1.5, 1.54))
    out = d.flush()
    assert len(out) == 2
    m = next(c for c in out if c.track_id == 1)
    assert (m.start_idx, m.end_idx, m.confidence) == (10, 13, 0.8)


def test_cross_class_duplicate_detections_are_suppressed():
    from tvd.core.types import Detection, VehicleClass
    from tvd.perception.detector import suppress_cross_class
    car = Detection((100, 100, 200, 160), VehicleClass.PRIVATE_CAR, 0.64)
    truck = Detection((101, 99, 201, 161), VehicleClass.TRUCK, 0.63)   # same vehicle, other class
    other = Detection((230, 100, 330, 160), VehicleClass.PRIVATE_CAR, 0.50)  # neighbour, no overlap
    partly = Detection((150, 100, 250, 160), VehicleClass.BUS, 0.40)   # IoU 1/3 with car: kept
    assert suppress_cross_class([truck, other, car, partly]) == [car, other, partly]


def test_evaluation_matching_counts_tp_fp_fn_and_ignored():
    from tvd.evaluation.matching import GtEvent, match
    cand = lambda t, x, y: {"id": f"c{t}", "type": "RED_LIGHT", "end_t": t, "confidence": 0.9,
                            "bbox": [x - 20, y - 30, x + 20, y]}
    gt = [GtEvent("a.mp4", "RED_LIGHT", 2.0, 100, 200),             # detected
          GtEvent("a.mp4", "RED_LIGHT", 2.1, 400, 200, "ignore"),   # exempt vehicle, detected
          GtEvent("a.mp4", "RED_LIGHT", 8.0, 100, 200),             # missed
          GtEvent("b.mp4", "RED_LIGHT", 2.0, 100, 200)]             # other video, missed
    cands = {"a.mp4": [cand(2.2, 110, 205), cand(2.0, 395, 198), cand(5.0, 100, 200),  # 3rd: wrong time
                       cand(2.0, 700, 200)],                                            # 4th: wrong place
             "b.mp4": [], "c.mp4": []}
    c = match(cands, gt).counts()
    assert (c.tp, c.fp, c.fn, c.ignored) == (1, 2, 2, 1)
    assert c.precision == 1 / 3 and c.recall == 1 / 3


def test_wrong_way_flags_close_together_in_one_lane_are_merged():
    from tvd.core.types import Candidate, ViolationType
    from tvd.violations.dedup import merge_wrong_way

    def ww(track, t0, t1, lane="RAMP"):
        return Candidate(ViolationType.ILLEGAL_TURN, track, 0, int(t1 * 30),
                         {"variant": "wrong_way", "lane": lane}, confidence=0.6, start_t=t0, end_t=t1)

    other = Candidate(ViolationType.RED_LIGHT, 9, 0, 30, {}, confidence=0.9, start_t=1.0, end_t=1.0)
    out = merge_wrong_way([ww(1, 2.7, 3.7), ww(2, 3.6, 4.6), ww(3, 7.2, 8.2),   # one vehicle, three pieces
                           ww(4, 20.0, 21.0),                                   # a later vehicle
                           ww(5, 3.0, 4.0, lane="OTHER"), other], gap_s=3.0)
    kept = [c.track_id for c in out if c.measurement.get("variant") == "wrong_way"]
    assert sorted(kept) == [1, 4, 5] and other in out
    assert next(c for c in out if c.track_id == 1).measurement["merged_tracks"] == [2, 3]


def test_rider_does_not_suppress_the_motorcycle():
    from tvd.core.types import Detection, VehicleClass
    from tvd.perception.detector import suppress_cross_class

    rider = Detection((100, 100, 130, 160), VehicleClass.PEDESTRIAN, 0.9)
    bike = Detection((100, 104, 130, 162), VehicleClass.MOTORCYCLE, 0.5)
    car = Detection((300, 100, 400, 180), VehicleClass.PRIVATE_CAR, 0.9)
    truck = Detection((301, 100, 400, 181), VehicleClass.TRUCK, 0.4)   # same vehicle, second label
    out = suppress_cross_class([rider, bike, car, truck])
    assert bike in out and rider in out and car in out and truck not in out
