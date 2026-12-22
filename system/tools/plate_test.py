"""Plate-only test: read plates in videos and score against ground truth.

  python tools/plate_test.py data/raw/agh/*.avi \
      --gt data/raw/agh/VQ_KT_AGH_PARGING_LOT.csv --no-grammar --device mps --out data/plate_test

Ground truth CSV: columns SRC (video stem part, e.g. "src1") and Vehicle_registration_plate,
separated by ';' or ','. Without --gt it just prints what it read.
--no-grammar: foreign plates; skip the Ethiopian unified-layout check (ABC1234).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tvd.alpr.video import DEFAULT_WEIGHTS, PlateOptions, VideoPlateReader, norm  # noqa: E402


def edit_distance(a: str, b: str) -> int:
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
    return d[-1]


def load_gt(path: str) -> dict[str, str]:
    text = Path(path).read_text()
    delim = ";" if text.count(";") > text.count(",") else ","
    gt = {}
    for row in csv.DictReader(text.splitlines(), delimiter=delim):
        key = (row.get("SRC") or row.get("video") or "").strip()
        if key:
            gt[key] = norm(row.get("Vehicle_registration_plate") or row.get("plate") or "")
    return gt


def gt_for(video: Path, gt: dict[str, str]) -> str | None:
    stem = video.stem.lower()
    for k in sorted(gt, key=len, reverse=True):
        if re.search(rf"(^|_){re.escape(k.lower())}(_|$)", stem):
            return gt[k]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--gt")
    ap.add_argument("--weights", default=DEFAULT_WEIGHTS)
    ap.add_argument("--ocr-model", default="cct-s-v2-global-model")
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--device", default=None)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--min-width", type=float, default=60)
    ap.add_argument("--no-grammar", action="store_true")
    ap.add_argument("--out", help="folder for annotated videos, crops and results.json")
    a = ap.parse_args()

    reader = VideoPlateReader(a.weights, a.ocr_model)
    opts = PlateOptions(a.conf, a.imgsz, a.device, a.stride, a.min_width, grammar=not a.no_grammar)
    gt = load_gt(a.gt) if a.gt else {}
    results, rows = [], []
    for v in map(Path, a.videos):
        t0 = time.time()
        res = reader.run(v, opts, Path(a.out) / v.stem if a.out else None)
        read = [p for p in res["plates"] if p["text"]]
        main_p = max(read, key=lambda p: p["frames_read"], default=None)
        truth = gt_for(v, gt) if gt else None
        res["truth"] = truth
        if truth is not None:
            got = main_p["text"] if main_p else ""
            res["exact"] = got == truth
            res["char_errors"] = edit_distance(got, truth)
        results.append(res)
        status = "-" if truth is None else ("OK" if res["exact"] else f"x ({res['char_errors']} err)")
        rows.append((v.name, truth or "-", main_p["text"] if main_p else "(none)",
                     main_p["median_width_px"] if main_p else "-", main_p["frames_read"] if main_p else 0,
                     main_p["agreement"] if main_p else "-", len(res["plates"]), status))
        print(f"{v.name}: {rows[-1][2]} (truth {rows[-1][1]}) {status}  [{time.time() - t0:.0f}s]", flush=True)

    print("\n| video | truth | read | plate px | frames read | per-frame agreement | plates found | result |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        print("| " + " | ".join(map(str, r)) + " |")
    scored = [r for r in results if r.get("truth")]
    if scored:
        exact = sum(r["exact"] for r in scored)
        chars = sum(len(r["truth"]) for r in scored)
        errs = sum(r["char_errors"] for r in scored)
        print(f"\nexact match: {exact}/{len(scored)} = {exact / len(scored):.0%}")
        print(f"character accuracy: {1 - errs / chars:.1%}  ({errs} errors / {chars} chars)")
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        Path(a.out, "results.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
