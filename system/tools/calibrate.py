"""Interactive calibration editor (FR-010 to FR-015), OpenCV window. Stopgap until the web editor.

  python tools/calibrate.py --video data/raw/cam1/clip.mp4 --out calibrations/cam1.json

Keys (choose a mode, then left-click points; ENTER finishes the shape, BACKSPACE undoes a point):
  s  stop line (2 points, then 2 more for travel direction: from -> to)
  l  lane polygon (asks id, permitted movements, one-way)
  e  entry zone polygon       x  exit zone polygon
  r  restricted (no-stopping) polygon
  g  signal ROI polygon (around the signal head lamps)
  v  speed zone: polygon, then entry line (2 pts), then exit line (2 pts)
  p  reference point: click image point, type world X Y in metres in the terminal
  w  save      q  quit
Reference points with online footage: use known road dimensions (lane width ~3.5 m,
dashed-line length/gap, crossing stripe widths). Record what you assumed in the notes field.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tvd.calibration import homography  # noqa: E402
from tvd.ingest.reader import reference_frame  # noqa: E402

COL = {"s": (0, 0, 255), "l": (0, 255, 0), "e": (255, 200, 0), "x": (0, 200, 255),
       "r": (0, 0, 180), "g": (255, 255, 255), "v": (255, 0, 255), "p": (0, 255, 255)}


class Editor:
    def __init__(self, img, doc):
        self.img = img
        self.doc = doc
        self.mode = None
        self.pts: list[list[int]] = []
        self.stage: list = []

    def click(self, ev, x, y, *_):
        if ev == cv2.EVENT_LBUTTONDOWN and self.mode:
            self.pts.append([int(x), int(y)])
            if self.mode == "p":
                self.finish()

    def draw(self):
        im = self.img.copy()
        d = self.doc

        def poly(pts, c, closed=True):
            if len(pts) > 1:
                cv2.polylines(im, [np.array(pts, np.int32)], closed, c, 2)

        for s in d["stop_lines"]:
            poly(s["pts"], COL["s"], False)
            a = np.array(s["pts"]).mean(axis=0).astype(int)
            b = (a + np.array(s["travel_dir"]) * 60).astype(int)
            cv2.arrowedLine(im, tuple(a), tuple(b), COL["s"], 2)
            cv2.putText(im, s["id"], tuple(a), 0, 0.6, COL["s"], 2)
        for k, key in (("lanes", "l"), ("entry_zones", "e"), ("exit_zones", "x"), ("restricted", "r")):
            for z in d[k]:
                poly(z["polygon"], COL[key])
                cv2.putText(im, z["id"], tuple(z["polygon"][0]), 0, 0.6, COL[key], 2)
        if d.get("signal_roi"):
            poly(d["signal_roi"]["polygon"], COL["g"])
        if d.get("speed_zone"):
            sz = d["speed_zone"]
            poly(sz["polygon"], COL["v"])
            poly(sz["entry_line"], COL["v"], False)
            poly(sz["exit_line"], COL["v"], False)
        for rp in d["reference_points"]:
            cv2.circle(im, tuple(rp["img"]), 5, COL["p"], -1)
            cv2.putText(im, f'{rp["world"]}', (rp["img"][0] + 6, rp["img"][1]), 0, 0.45, COL["p"], 1)
        for p in self.pts:
            cv2.circle(im, tuple(p), 4, COL.get(self.mode, (255, 255, 255)), -1)
        poly(self.pts, COL.get(self.mode, (255, 255, 255)), False)
        cv2.putText(im, f"mode: {self.mode or '-'}  (s l e x r g v p | w save q quit)", (10, im.shape[0] - 12),
                    0, 0.7, (255, 255, 255), 2)
        return im

    def finish(self):
        m, pts, d = self.mode, self.pts, self.doc
        if m == "s":
            if len(pts) < 4:
                print("stop line needs 4 clicks: 2 for the line, 2 for travel direction"); return
            dv = np.array(pts[3]) - np.array(pts[2])
            dv = (dv / (np.linalg.norm(dv) or 1)).round(3).tolist()
            sid = input(f"stop line id [SL{len(d['stop_lines']) + 1}]: ") or f"SL{len(d['stop_lines']) + 1}"
            lanes = input("lanes governed (comma ids, blank=all): ").strip()
            d["stop_lines"].append({"id": sid, "pts": pts[:2], "travel_dir": dv,
                                    "lanes": [x for x in lanes.split(",") if x], "exempt_movements": []})
        elif m == "l":
            lid = input(f"lane id [L{len(d['lanes']) + 1}]: ") or f"L{len(d['lanes']) + 1}"
            perm = input("permitted movements as ENTRY>EXIT, comma separated (e.g. A>B,A>C): ").strip()
            one_way = input("one-way lane? [y/N]: ").lower().startswith("y")
            lane = {"id": lid, "polygon": pts, "direction": None,
                    "permitted": [m.split(">") for m in perm.split(",") if ">" in m], "one_way": one_way}
            if one_way:
                print("click 2 points for the legal direction, then ENTER")
                self.stage = ["lane_dir", lane]; self.pts = []; return
            d["lanes"].append(lane)
        elif m in ("e", "x"):
            k = "entry_zones" if m == "e" else "exit_zones"
            zid = input(f"{k[:-1]} id: ").strip() or chr(65 + len(d["entry_zones"]) + len(d["exit_zones"]))
            d[k].append({"id": zid, "polygon": pts})
        elif m == "r":
            rid = input(f"restricted id [R{len(d['restricted']) + 1}]: ") or f"R{len(d['restricted']) + 1}"
            dwell = float(input("dwell threshold seconds [60]: ") or 60)
            gated = input("pause while signal is red (queue area)? [y/N]: ").lower().startswith("y")
            d["restricted"].append({"id": rid, "polygon": pts, "dwell_s": dwell, "signal_gated": gated})
        elif m == "g":
            gov = input("stop lines governed (comma ids): ").strip()
            d["signal_roi"] = {"polygon": pts, "governs": [x for x in gov.split(",") if x]}
        elif m == "v":
            if len(pts) < 7:
                print("speed zone: polygon (>=3) + entry line (2) + exit line (2); click all, then ENTER"); return
            lim = float(input("posted limit km/h [50]: ") or 50)
            d["speed_zone"] = {"polygon": pts[:-4], "entry_line": pts[-4:-2], "exit_line": pts[-2:],
                               "limit_kmh": lim, "margin_kmh": 5}
        elif m == "p":
            xy = input(f"world X Y metres for image point {pts[0]}: ").split()
            d["reference_points"].append({"img": pts[0], "world": [float(xy[0]), float(xy[1])]})
            self.report()
        self.pts = []

    def finish_stage(self):
        kind, lane = self.stage
        if kind == "lane_dir" and len(self.pts) >= 2:
            dv = np.array(self.pts[1]) - np.array(self.pts[0])
            lane["direction"] = (dv / (np.linalg.norm(dv) or 1)).round(3).tolist()
            self.doc["lanes"].append(lane)
        self.stage, self.pts = [], []

    def report(self):
        r = homography.solve(self.doc["reference_points"])
        print(f"homography: {r.status.value} reproj={r.reprojection_error_m} loo={r.loo_error_m} {r.warnings}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--at", type=float, default=1.0, help="reference frame time (s)")
    a = ap.parse_args()
    img = reference_frame(a.video, a.at)
    out = Path(a.out)
    doc = json.loads(out.read_text()) if out.exists() else {
        "version": 1, "frame_size": [img.shape[1], img.shape[0]], "source": a.video, "notes": "",
        "stop_lines": [], "lanes": [], "entry_zones": [], "exit_zones": [], "restricted": [],
        "signal_roi": None, "speed_zone": None, "reference_points": []}
    if out.exists():
        doc["version"] = doc.get("version", 1) + 1  # edits create a new version (SDD 3.3)
    ed = Editor(img, doc)
    cv2.namedWindow("calibrate", cv2.WINDOW_NORMAL)
    cv2.setMouseCallback("calibrate", ed.click)
    while True:
        cv2.imshow("calibrate", ed.draw())
        k = cv2.waitKey(30) & 0xFF
        if k == 255:
            continue
        ch = chr(k)
        if ch in COL:
            ed.mode, ed.pts = ch, []
        elif k in (13, 10):
            ed.finish_stage() if ed.stage else ed.finish()
        elif k in (8, 127) and ed.pts:
            ed.pts.pop()
        elif ch == "w":
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(doc, indent=2))
            print(f"saved {out} (version {doc['version']})")
        elif ch == "q":
            break
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
