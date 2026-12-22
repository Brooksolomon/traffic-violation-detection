"""Processing jobs behind the web app: the queue, the single worker, and what is kept on disk.

One worker thread (one GPU), so jobs run one at a time in upload order. Each job's state lives in
data/jobs/<id>/job.json, so the list survives a server restart (a job that was running at
shutdown is marked failed). A job is either a plate-reading scan or a violation scan.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
import traceback
from pathlib import Path

from fastapi import HTTPException

log = logging.getLogger("tvd.jobs")

DATA = Path("data")
JOBS = DATA / "jobs"
UPLOADS = DATA / "raw" / "uploads"
CALIBRATIONS = Path("calibrations")


def job_checks(job: dict) -> list[str]:
    """What a job looks for, so the list can be grouped: 'plates' for a plate-reading job, else the
    violation types its camera calibration is set up for (a rule runs only if its geometry is drawn)."""
    if job.get("mode") == "plates":
        return ["plates"]
    try:
        doc = json.loads((CALIBRATIONS / f"{job['options'].get('calibration')}.json").read_text())
    except (OSError, ValueError, KeyError):
        return []
    out = []
    if doc.get("stop_lines"):
        out.append("RED_LIGHT")
    lanes = doc.get("lanes", [])
    if any(l.get("one_way") for l in lanes):
        out.append("WRONG_WAY")
    if doc.get("entry_zones") and any(l.get("permitted") for l in lanes):
        out.append("ILLEGAL_TURN")
    if doc.get("speed_zone"):
        out.append("SPEEDING_SCREENING")
    if doc.get("restricted"):
        out.append("ILLEGAL_STOP")
    return out


class JobStore:
    def __init__(self):
        JOBS.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.q: queue.Queue[str] = queue.Queue()
        self.cancel: set[str] = set()
        self._video_plates = None
        self._vehicle_plates = None
        for p in JOBS.glob("*/job.json"):  # recover after restart
            j = json.loads(p.read_text())
            if j["status"] in ("queued", "running"):
                j["status"], j["error"] = "failed", "server restarted while job was running"
                p.write_text(json.dumps(j, indent=2))
        threading.Thread(target=self._worker, daemon=True).start()

    # --- persistence -------------------------------------------------------
    def path(self, jid: str) -> Path:
        if not jid.replace("-", "").isalnum():
            raise HTTPException(400, "bad job id")
        return JOBS / jid

    def get(self, jid: str) -> dict:
        p = self.path(jid) / "job.json"
        if not p.exists():
            raise HTTPException(404, "job not found")
        return json.loads(p.read_text())

    def save(self, job: dict):
        with self.lock:
            d = self.path(job["id"])
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / "job.json.tmp"
            tmp.write_text(json.dumps(job, indent=2, ensure_ascii=False))
            tmp.replace(d / "job.json")

    def update(self, jid: str, **kw):
        j = self.get(jid)
        j.update(kw)
        self.save(j)
        return j

    def all(self) -> list[dict]:
        jobs = [json.loads(p.read_text()) for p in JOBS.glob("*/job.json")]
        for j in jobs:
            res = j.pop("result", None) or {}  # list view stays light
            j["checks"] = job_checks(j)
            j["flagged"] = res.get("candidates") if j["mode"] == "violations" else None
        return sorted(jobs, key=lambda j: j["created"], reverse=True)

    # --- execution ---------------------------------------------------------
    def submit(self, job: dict):
        self.save(job)
        self.q.put(job["id"])

    def _worker(self):
        while True:
            jid = self.q.get()
            try:
                job = self.get(jid)
                if jid in self.cancel:
                    self.update(jid, status="cancelled")
                    continue
                self.update(jid, status="running", started=time.time())
                result = self._run(job)
                status = "cancelled" if jid in self.cancel else "done"
                self.update(jid, status=status, finished=time.time(), progress=1.0, result=result)
            except Exception as e:  # keep the worker alive
                log.exception("job %s failed", jid)
                self.update(jid, status="failed", finished=time.time(), error=f"{e}",
                            trace=traceback.format_exc()[-2000:])

    def _progress(self, jid: str):
        last = [0.0]

        def cb(done: int, total: int):
            now = time.time()
            if now - last[0] > 0.5 or done >= total:
                last[0] = now
                self.update(jid, progress=round(done / total, 3) if total else 0.0)
        return cb

    def _plates(self, grammar: bool):
        """Plate reader for flagged vehicles, loaded once. None if the models are not installed, so a
        violation scan still runs without plate reads."""
        if self._vehicle_plates is None:
            try:
                from tvd.alpr.recognizer import FastPlateOcrRecognizer, PlateDetector, VehiclePlateReader
                from tvd.alpr.video import DEFAULT_WEIGHTS
                from tvd.core.config import DEFAULT as CFG

                if not Path(DEFAULT_WEIGHTS).exists():
                    raise FileNotFoundError(DEFAULT_WEIGHTS)
                self._vehicle_plates = VehiclePlateReader(PlateDetector(DEFAULT_WEIGHTS), FastPlateOcrRecognizer(),
                                                     min_width_px=CFG.plate_min_width_px,
                                                     min_char_conf=CFG.plate_min_char_conf)
            except Exception as e:  # missing weights or optional OCR package
                log.warning("plate reading unavailable for violation scans: %s", e)
                return None
        self._vehicle_plates.grammar = grammar
        return self._vehicle_plates

    def _run(self, job: dict) -> dict:
        jid, opts = job["id"], job["options"]
        cancelled = lambda: jid in self.cancel  # noqa: E731
        if job["mode"] == "plates":
            from tvd.alpr.video import PlateOptions, VideoPlateReader

            if self._video_plates is None:
                self._video_plates = VideoPlateReader()
            po = PlateOptions(device=opts.get("device"), stride=int(opts.get("stride", 1)),
                              min_width=float(opts.get("min_width", 60)),
                              grammar=bool(opts.get("ethiopian_format", False)))
            return self._video_plates.run(job["video_path"], po, self.path(jid),
                                          self._progress(jid), cancelled)

        from tvd.pipeline.runner import run as run_pipeline

        cal = CALIBRATIONS / f"{opts['calibration']}.json"
        if not cal.exists():
            raise ValueError(f"calibration {cal} not found")
        plates = self._plates(grammar=bool(opts.get("ethiopian_format")))
        s = run_pipeline(job["video_path"], str(cal), opts.get("camera") or opts["calibration"],
                         str(DATA / "evidence"), stride=int(opts.get("stride", 1)),
                         signal_csv=opts.get("signal_csv") or None,
                         max_seconds=opts.get("max_seconds") or None,
                         progress=self._progress(jid), cancelled=cancelled, job_id=jid,
                         annotated=str(self.path(jid) / "annotated.mp4"), plates=plates)
        by_type: dict[str, int] = {}
        s["plates_enabled"] = plates is not None
        for c in s["candidates"]:
            by_type[c["type"]] = by_type.get(c["type"], 0) + 1
        keep = ("id", "type", "track_id", "vehicle_class", "start_t", "end_t", "measurement", "confidence",
                "plate")
        return {"tracks": s["tracks"], "candidates": len(s["candidates"]), "by_type": by_type,
                "evidence_job": s["job_id"], "calibration_status": s["calibration_status"],
                "fps": s["fps_eff"], "duration_s": s["duration_s"], "plates_enabled": s["plates_enabled"],
                "annotated_video": "annotated.mp4" if (self.path(jid) / "annotated.mp4").exists() else None,
                "violations": sorted(({k: c[k] for k in keep} for c in s["candidates"]),
                                     key=lambda c: c["end_t"])}


_STORE: JobStore | None = None


def store() -> JobStore:
    """The one JobStore of this server, created (and its worker started) on first use."""
    global _STORE
    if _STORE is None:
        _STORE = JobStore()
    return _STORE
