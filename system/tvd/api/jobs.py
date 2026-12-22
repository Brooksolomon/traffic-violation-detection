"""Job endpoints for the web app: upload a video, list jobs, follow one, fetch its files.
The queue and the worker are in job_store.py."""
from __future__ import annotations

import os
import shutil
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .job_store import CALIBRATIONS, DATA, UPLOADS, store

ALLOWED = {".mp4", ".mkv", ".avi", ".mov"}  # FR-001 (+ .mov for phone footage)

router = APIRouter(prefix="/api/v1")


@router.get("/calibrations")
def calibrations():
    return sorted(p.stem for p in CALIBRATIONS.glob("*.json"))


@router.post("/jobs")
async def create_job(file: UploadFile = File(...), mode: str = Form("plates"),
                     calibration: str | None = Form(None), camera: str = Form("cam1"),
                     stride: int = Form(1), ethiopian_format: bool = Form(False),
                     device: str | None = Form(None), signal_csv: str | None = Form(None),
                     max_seconds: float | None = Form(None)):
    if mode not in ("plates", "violations"):
        raise HTTPException(422, "mode must be plates or violations")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(422, f"unsupported file type {ext}; use {sorted(ALLOWED)}")
    if mode == "violations" and not calibration:
        raise HTTPException(409, "violations mode needs a calibration (FR-005)")
    if signal_csv:  # research fallback (SDD 3.6): a signal-timing file already on the server
        p = Path(signal_csv).resolve()
        if p.suffix != ".csv" or not p.is_relative_to((DATA / "raw").resolve()) or not p.is_file():
            raise HTTPException(422, "signal_csv must be an existing .csv under data/raw")
    jid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    UPLOADS.mkdir(parents=True, exist_ok=True)
    dst = UPLOADS / f"{jid}{ext}"
    with open(dst, "wb") as f:
        shutil.copyfileobj(file.file, f, length=1 << 20)
    job = {"id": jid, "mode": mode, "status": "queued", "progress": 0.0, "created": time.time(),
           "filename": file.filename, "video_path": str(dst),
           "options": {"calibration": calibration, "stride": stride,
                       "camera": calibration if camera == "cam1" and calibration else camera,
                       "signal_csv": signal_csv, "max_seconds": max_seconds,
                       "ethiopian_format": ethiopian_format,
                       "device": device or os.environ.get("TVD_DEVICE") or None}}  # e.g. mps, 0, cpu
    store().submit(job)
    return job


@router.get("/jobs")
def list_jobs():
    return store().all()


@router.get("/jobs/{jid}")
def get_job(jid: str):
    return store().get(jid)


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: str):
    j = store().get(jid)
    if j["status"] in ("queued", "running"):
        store().cancel.add(jid)
    return {"ok": True}


@router.get("/jobs/{jid}/files/{name:path}")
def job_file(jid: str, name: str):
    base = store().path(jid).resolve()
    p = (base / name).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)


@router.get("/jobs/{jid}/source")
def job_source(jid: str):
    return FileResponse(store().get(jid)["video_path"])
