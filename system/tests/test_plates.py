"""Plate reading for a flagged vehicle, with a fake detector and OCR (no models needed)."""


def test_vehicle_plate_reader_takes_centre_plate_and_never_guesses():
    import numpy as np

    from tvd.alpr.recognizer import VehiclePlateReader
    from tvd.core.types import Track, TrackPoint, VehicleClass

    class Det:  # two plates in the vehicle box: a neighbour's at the left edge, its own in the middle
        def __init__(self, w): self.w = w
        def detect(self, crop):
            q = lambda x, w: np.array([[x, 50], [x + w, 50], [x + w, 70], [x, 70]], dtype=np.float32)
            return [(q(0, 90), 0.9), (q(100 - self.w / 2, self.w), 0.8)]

    class Ocr:
        def read_one(self, img): return ("hv12 ffl" if img.shape[1] < 80 else "WRONG", [0.9] * 8)

    tr = Track(1)
    tr.points = [TrackPoint(i, i / 10, (100, 100, 300, 200), (200, 200), None, VehicleClass.PRIVATE_CAR, 0.9)
                 for i in range(5)]
    frames = {i: np.random.default_rng(i).integers(0, 255, (300, 400, 3), dtype=np.uint8) for i in range(5)}

    pipe = VehiclePlateReader(Det(60), Ocr(), min_width_px=50, grammar=False)
    r = pipe.read(tr, frames)
    assert r.text == "HV12FFL" and not r.partial  # own plate, normalised; neighbour's ignored
    assert pipe.last_crop is not None and pipe.last_crop.shape[1] < 80

    class Blurred(Ocr):
        def read_one(self, img): return ("WC1530", [0.35] * 6)

    r = VehiclePlateReader(Det(60), Blurred(), min_width_px=50, grammar=False).read(tr, frames)
    assert r.text == "" and r.partial  # low-confidence guesses are not reported as a plate

    r = pipe.read(tr, {0: frames[0]})  # a single readable frame cannot be cross-checked
    assert r.text == "" and r.partial

    small = VehiclePlateReader(Det(30), Ocr(), min_width_px=50, grammar=False)
    r = small.read(tr, frames)
    assert r.text == "" and r.partial  # found but too small: no text is made up
    assert small.last_crop is not None
