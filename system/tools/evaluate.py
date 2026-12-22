"""Run the pipeline on a set of clips and score it against ground truth (S9).

  python tools/evaluate.py --manifest data/eval/pensacola/manifest.csv \\
                           --gt data/eval/pensacola/ground_truth.csv --device mps

Manifest CSV columns: video, calibration, camera, signal_csv (optional), max_seconds (optional).
Ground-truth CSV: see tvd/evaluation/matching.py.

Evidence for each clip goes to data/eval/runs/<run>/<clip>/ (kept apart from data/evidence so
evaluation runs do not fill the review queue) and the score to data/eval/runs/<run>/report.json.
Use --reuse <run> to score an earlier run again without running the pipeline.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import time
from pathlib import Path

from tvd.evaluation.matching import load_ground_truth, match


def fmt(v) -> str:
    return "  n/a" if v is None else f"{v:5.2f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--out", default="data/eval/runs")
    ap.add_argument("--reuse", help="name of an earlier run under --out to score again")
    ap.add_argument("--weights", default="data/models/yolo11s.pt")
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--device", default=None)
    ap.add_argument("--modules", default="red_light")
    ap.add_argument("--tol-s", type=float, default=1.5)
    ap.add_argument("--tol-px", type=float, default=100.0)
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    rows = list(csv.DictReader(open(a.manifest, newline="")))
    run_dir = Path(a.out) / (a.reuse or time.strftime("%Y%m%d-%H%M%S"))
    candidates: dict[str, list[dict]] = {}
    if a.reuse:
        for r in rows:
            job = run_dir / Path(r["video"]).stem / "job.json"
            candidates[r["video"]] = json.loads(job.read_text())["candidates"]
    else:
        from tvd.perception.detector import UltralyticsDetector
        from tvd.pipeline.runner import run
        det = UltralyticsDetector(a.weights, imgsz=a.imgsz, device=a.device)
        for r in rows:
            stem = Path(r["video"]).stem
            print(f"running {r['video']} ...", flush=True)
            s = run(r["video"], r["calibration"], r.get("camera") or stem, str(run_dir), det,
                    a.modules.split(","), 1, (r.get("signal_csv") or "").strip() or None, None,
                    float(r["max_seconds"]) if (r.get("max_seconds") or "").strip() else None,
                    job_id=stem)
            candidates[r["video"]] = s["candidates"]

    rep = match(candidates, load_ground_truth(a.gt), a.tol_s, a.tol_px)

    print(f"\n{'clip':<10}{'status':<9}{'type':<11}{'t (s)':>7}  detail")
    for o in sorted(rep.outcomes, key=lambda o: (o.video, (o.candidate or {}).get("end_t", o.gt.t_s if o.gt else 0))):
        t = o.candidate["end_t"] if o.candidate else o.gt.t_s
        detail = (o.gt.note if o.gt else "") or (o.candidate or {}).get("id", "")
        print(f"{Path(o.video).stem:<10}{o.status:<9}{o.type:<11}{t:>7.2f}  {detail}")
    quiet = [v for v in candidates if not any(o.video == v for o in rep.outcomes)]
    for v in quiet:
        print(f"{Path(v).stem:<10}{'-':<9}{'':<11}{'':>7}  no ground truth, no candidates")

    print(f"\n{'type':<22}{'TP':>4}{'FP':>4}{'FN':>4}{'ign':>5}  precision  recall")
    summary = {}
    for t in rep.types + ["ALL"]:
        c = rep.counts(None if t == "ALL" else t)
        summary[t] = c.as_dict()
        print(f"{t:<22}{c.tp:>4}{c.fp:>4}{c.fn:>4}{c.ignored:>5}      {fmt(c.precision)}   {fmt(c.recall)}")
    print(f"clips: {len(candidates)}   tolerances: {a.tol_s} s, {a.tol_px:.0f} px")

    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "report.json").write_text(json.dumps({
        "manifest": a.manifest, "ground_truth": a.gt, "tol_s": a.tol_s, "tol_px": a.tol_px,
        "clips": len(candidates), "summary": summary,
        "outcomes": [{"video": o.video, "type": o.type, "status": o.status,
                      "candidate_id": o.candidate["id"] if o.candidate else None,
                      "candidate_t": o.candidate["end_t"] if o.candidate else None,
                      "confidence": o.candidate["confidence"] if o.candidate else None,
                      "gt_t": o.gt.t_s if o.gt else None, "gt_label": o.gt.label if o.gt else None,
                      "gt_note": o.gt.note if o.gt else None} for o in rep.outcomes],
    }, indent=2))
    print(f"report: {run_dir / 'report.json'}")


if __name__ == "__main__":
    main()
