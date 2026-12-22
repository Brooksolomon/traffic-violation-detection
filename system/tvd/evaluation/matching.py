"""Evaluation against ground truth (SDD subsystem S9): match candidates to labelled events
and report precision / recall per violation type.

Ground-truth CSV columns:
  video   path of the video file, as given in the manifest
  type    RED_LIGHT | ILLEGAL_TURN | SPEEDING_SCREENING | ILLEGAL_STOP
  t_s     time of the event in the video, seconds
  x, y    where the vehicle is at that time (bottom-centre of the vehicle, pixels)
  label   violation -> must be detected
          ignore    -> a real event that should not count either way (exempt vehicle, or a
                       case the annotator could not decide); a candidate matched to it is
                       neither a true nor a false positive
  note    free text

A candidate matches a ground-truth row of the same video and type when it lies within
`tol_s` seconds and `tol_px` pixels of it. Matching is one-to-one, closest in time first.
Unmatched candidates are false positives; unmatched `violation` rows are false negatives.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class GtEvent:
    video: str
    type: str
    t_s: float
    x: float
    y: float
    label: str = "violation"
    note: str = ""


@dataclass
class Outcome:
    """One row of the result: a candidate, a ground-truth event, or a matched pair."""
    video: str
    type: str
    status: str  # TP | FP | FN | IGNORED
    candidate: Optional[dict] = None
    gt: Optional[GtEvent] = None


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    ignored: int = 0

    @property
    def precision(self) -> Optional[float]:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> Optional[float]:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    def as_dict(self) -> dict:
        r = lambda v: None if v is None else round(v, 3)
        return {"tp": self.tp, "fp": self.fp, "fn": self.fn, "ignored": self.ignored,
                "precision": r(self.precision), "recall": r(self.recall)}


@dataclass
class Report:
    outcomes: list[Outcome] = field(default_factory=list)

    def counts(self, type_: str | None = None) -> Counts:
        c = Counts()
        for o in self.outcomes:
            if type_ and o.type != type_:
                continue
            if o.status == "TP":
                c.tp += 1
            elif o.status == "FP":
                c.fp += 1
            elif o.status == "FN":
                c.fn += 1
            else:
                c.ignored += 1
        return c

    @property
    def types(self) -> list[str]:
        return sorted({o.type for o in self.outcomes})


def load_ground_truth(path: str | Path) -> list[GtEvent]:
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            label = (r.get("label") or "violation").strip().lower()
            if label not in ("violation", "ignore"):
                raise ValueError(f"{path}: label must be 'violation' or 'ignore', got {label!r}")
            out.append(GtEvent(r["video"].strip(), r["type"].strip().upper(), float(r["t_s"]),
                               float(r["x"]), float(r["y"]), label, (r.get("note") or "").strip()))
    return out


def candidate_point(c: dict) -> Optional[tuple[float, float]]:
    """Bottom-centre of the candidate's box at the event (None for old manifests without bbox)."""
    b = c.get("bbox")
    return ((b[0] + b[2]) / 2, b[3]) if b else None


def match(candidates: dict[str, list[dict]], gt: list[GtEvent], tol_s: float = 1.5,
          tol_px: float = 100.0) -> Report:
    """candidates: video path -> candidate manifests produced for that video.
    Every video that was run must be a key, even with an empty list, so that a clip with
    no ground truth and no candidates is still part of the evaluation."""
    rep = Report()
    for video, cands in candidates.items():
        events = [g for g in gt if g.video == video]
        pairs = []
        for ci, c in enumerate(cands):
            pt = candidate_point(c)
            for gi, g in enumerate(events):
                if g.type != c["type"]:
                    continue
                dt = abs(c["end_t"] - g.t_s)
                if dt > tol_s:
                    continue
                if pt is not None and ((pt[0] - g.x) ** 2 + (pt[1] - g.y) ** 2) ** 0.5 > tol_px:
                    continue
                pairs.append((dt, ci, gi))
        used_c: set[int] = set()
        used_g: set[int] = set()
        for _, ci, gi in sorted(pairs):
            if ci in used_c or gi in used_g:
                continue
            used_c.add(ci)
            used_g.add(gi)
            g = events[gi]
            rep.outcomes.append(Outcome(video, g.type, "TP" if g.label == "violation" else "IGNORED",
                                        cands[ci], g))
        for ci, c in enumerate(cands):
            if ci not in used_c:
                rep.outcomes.append(Outcome(video, c["type"], "FP", c, None))
        for gi, g in enumerate(events):
            if gi not in used_g and g.label == "violation":
                rep.outcomes.append(Outcome(video, g.type, "FN", None, g))
    return rep
