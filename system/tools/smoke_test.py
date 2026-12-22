"""End-to-end smoke test, no model download: synthetic video, fake detector, real tracker + rules + evidence.

  python tools/smoke_test.py   ->  data/smoke/evidence/<job>/...

Signal turns red at 2 s; a car crosses the stop line at ~2.7 s; expect one RED_LIGHT."""
import json, sys, logging
import cv2, numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tvd.core.types import Detection, VehicleClass
from tvd.perception.detector import Detector
from tvd.pipeline.runner import run

D = "data/smoke"; Path(D).mkdir(parents=True, exist_ok=True); W, H, FPS = 960, 540, 25
vid = f"{D}/synth.mp4"
wr = cv2.VideoWriter(vid, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
car = lambda i: (480, 520 - 4 * i)  # foot point, moves up 4 px/frame
for i in range(FPS * 6):
    t = i / FPS
    img = np.full((H, W, 3), 60, np.uint8)
    cv2.line(img, (300, 250), (660, 250), (255, 255, 255), 3)
    cv2.rectangle(img, (850, 20), (900, 120), (20, 20, 20), -1)
    cv2.circle(img, (875, 45), 15, (0, 0, 255) if t >= 2 else (40, 40, 40), -1)
    cv2.circle(img, (875, 95), 15, (0, 255, 0) if t < 2 else (40, 40, 40), -1)
    x, y = car(i)
    if y > 20:
        cv2.rectangle(img, (x - 30, y - 50), (x + 30, y), (200, 120, 0), -1)
    wr.write(img)
wr.release()

class Fake(Detector):
    def __init__(self): self.i = -1
    classes = ["private_car"]
    def detect(self, frame):
        self.i += 1
        x, y = car(self.i)
        return [Detection((x - 30, y - 50, x + 30, y), VehicleClass.PRIVATE_CAR, 0.9)] if y > 60 else []

cal = {"frame_size": [W, H], "stop_lines": [{"id": "SL1", "pts": [[300, 250], [660, 250]], "travel_dir": [0, -1], "lanes": []}],
       "lanes": [], "entry_zones": [], "exit_zones": [], "restricted": [],
       "signal_roi": {"polygon": [[850, 20], [900, 20], [900, 120], [850, 120]], "governs": ["SL1"]},
       "reference_points": []}
json.dump(cal, open(f"{D}/cal.json", "w"))
logging.basicConfig(level=logging.WARNING)
s = run(vid, f"{D}/cal.json", "synth", f"{D}/evidence", Fake(), ["red_light", "illegal_stop"], preview=f"{D}/preview.mp4")
for c in s["candidates"]:
    print(c["type"], c["measurement"], [a["file"] for a in c["assets"]])
