"""Human review of flagged vehicles (subset of SDD 6.1): the queue, one violation with its evidence,
the reviewer's decision, export of confirmed records, and counts by type and state.

Evidence packages are read from data/evidence/<job>/<id>/candidate.json. A decision is written
back to that file and appended to decisions.log, which is never rewritten (audit trail, FR-063).
File-backed for the demo; PostgreSQL and user roles come after M4.
"""
from __future__ import annotations

import json
import os
import time
from enum import Enum
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(os.environ.get("TVD_EVIDENCE", "data/evidence"))
router = APIRouter(prefix="/api/v1")


class Decision(str, Enum):
    CONFIRM = "CONFIRMED"
    REJECT = "REJECTED"
    UNDETERMINED = "UNDETERMINED"


REJECT_REASONS = {"not_a_violation", "wrong_vehicle", "signal_unclear", "occlusion",
                  "calibration_error", "duplicate", "other"}


class ReviewIn(BaseModel):
    decision: Decision
    reviewer: str
    reason: str | None = None
    plate_fix: str | None = None


def _all():
    for p in sorted(ROOT.glob("*/*/candidate.json")):
        yield p, json.loads(p.read_text())


def _find(vid: str) -> tuple[Path, dict]:
    for p, c in _all():
        if c["id"] == vid:
            return p, c
    raise HTTPException(404, "violation not found")


@router.get("/violations")
def queue(state: str | None = None, type: str | None = None, camera: str | None = None,
          sort: str = "confidence"):
    items = [c for _, c in _all()
             if (not state or c["state"] == state) and (not type or c["type"] == type)
             and (not camera or c["camera_id"] == camera)]
    items.sort(key=(lambda c: -c["confidence"]) if sort == "confidence" else (lambda c: c["start_t"]))
    return items


@router.get("/violations/{vid}")
def detail(vid: str):
    return _find(vid)[1]


@router.get("/violations/{vid}/assets/{name}")
def asset(vid: str, name: str):
    p, c = _find(vid)
    if name not in {a["file"] for a in c["assets"]}:
        raise HTTPException(404)
    return FileResponse(p.parent / name)


@router.post("/violations/{vid}/review")
def review(vid: str, body: ReviewIn):
    p, c = _find(vid)
    if c["state"] == "EXPORTED":
        raise HTTPException(409, "already exported")
    if body.decision == Decision.REJECT and body.reason not in REJECT_REASONS:
        raise HTTPException(422, f"reason must be one of {sorted(REJECT_REASONS)}")
    entry = {"t": time.time(), "reviewer": body.reviewer, "from": c["state"], "to": body.decision.value,
             "reason": body.reason, "plate_fix": body.plate_fix}
    c.setdefault("history", []).append(entry)
    c["state"] = body.decision.value
    if body.plate_fix:
        if not c.get("plate"):
            c["plate"] = {}
        c["plate"]["text_corrected"] = body.plate_fix
    p.write_text(json.dumps(c, indent=2, ensure_ascii=False))
    with open(ROOT / "decisions.log", "a") as f:  # append-only audit trail (FR-063)
        f.write(json.dumps({"id": vid, **entry}) + "\n")
    return c


@router.post("/exports")
def export(ids: list[str]):
    """FR-064/FR-070: only CONFIRMED records are exported. JSON schema: SRS 6.3 (TODO align fields)."""
    found = [_find(vid) for vid in ids]
    for p, c in found:
        if c["state"] != "CONFIRMED":
            raise HTTPException(409, f"{c['id']} is {c['state']}, only CONFIRMED can be exported")
    records = [dict(c) for _, c in found]  # snapshot before the state change
    for p, c in found:
        c["state"] = "EXPORTED"
        p.write_text(json.dumps(c, indent=2, ensure_ascii=False))
    return {"count": len(records), "records": records}


@router.get("/stats/summary")
def stats():
    by: dict[str, dict[str, int]] = {}
    for _, c in _all():
        by.setdefault(c["type"], {}).setdefault(c["state"], 0)
        by[c["type"]][c["state"]] += 1
    return by
