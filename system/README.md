# TVD: traffic violation detection system

The package layout follows the project's Software Design Document (SDD), which is not included in this repository.
Footage is **online, foreign traffic video**; the advisor approved this after the local authority declined to share CCTV.

## Code map

A video goes through the packages of `tvd/` in this order. `tvd/pipeline/runner.py` is the place to start reading.

| Step | Package | What it does | Main file |
|---|---|---|---|
| 1 | `tvd/ingest` | Reads frames and timestamps from the video | `reader.py` |
| 2 | `tvd/calibration` | Loads what an operator drew for this camera: stop lines, lanes, zones, signal region | `model.py` |
| 3 | `tvd/perception` | Finds vehicles in each frame, follows each one across frames, reads the traffic light | `detector.py`, `tracker.py`, `signal.py` |
| 4 | `tvd/violations` | One rule per violation type, applied to the tracked vehicles | see below |
| 5 | `tvd/alpr` | Reads the number plate of each flagged vehicle | `recognizer.py` |
| 6 | `tvd/evidence` | Writes stills, a clip, checksums and a manifest per flagged vehicle | `builder.py` |
| 7 | `tvd/api` + `web/` | Web server and dashboard: upload, results, human review | `main.py`, `web/src/pages/` |

Shared: `tvd/core` (data types, all thresholds in `config.py`, geometry) and `tvd/evaluation` (precision and recall against a hand-labelled answer sheet).

The violation rules, one file each in `tvd/violations/`:

| Violation | File | Needs in the calibration | Tested on real footage |
|---|---|---|---|
| Red-light running | `red_light.py` | stop line + signal region (or signal timing CSV) | 9 clips, Pensacola: 7 of 8 runners found, no false alarms (`tools/evaluate.py`) |
| Illegal turn | `illegal_turn.py` | entry zones, exit zones, permitted movements per lane | 1 clip, roundabout |
| Wrong-way driving | `wrong_way.py` | one-way lane with its direction | 4 clips, Irving thermal ramp cameras |
| Illegal stopping | `illegal_stop.py` | no-stopping zone with a time limit | 3 clips, UK yellow-box junctions |
| Speeding (screening) | `speeding.py` | speed zone + reference points with known distances | not yet: no footage with known distances |

Every rule implements the same small interface (`violations/base.py`), so adding a violation type means adding one file and one line in `RULES` in `pipeline/runner.py`.

Other folders: `calibrations/` (one JSON per camera), `tests/` (rules tested on synthetic tracks, no video needed), `tools/` (calibration editor, evaluation, stream capture), `data/` (footage, models, results; not source code).

## Setup

```bash
uv venv -p 3.12 .venv && source .venv/bin/activate
uv pip install -e ".[dev]"          # add ,alpr for plate OCR
pytest                               # rule tests on synthetic tracks, no video needed
python tools/smoke_test.py           # whole pipeline on a synthetic video (no model download)
tools/get_models.sh                  # YuNet face detector for blurring
```

## End-to-end in 4 commands

```bash
# 1. capture 30 min from a stream (logs source in data/raw/SOURCES.csv)
tools/capture_stream.sh https://www.youtube.com/watch?v=2juLrCH5w9U springboro 30

# 2. draw stop line, lanes, zones, signal ROI, speed zone, reference points
python tools/calibrate.py --video data/raw/springboro/<file>.mp4 --out calibrations/springboro.json

# 3. run the pipeline (first 5 min, with a debug video)
tvd-run --video data/raw/springboro/<file>.mp4 --calibration calibrations/springboro.json \
        --camera springboro --device mps --max-seconds 300 --preview data/preview.mp4

# 4. review API (dashboard talks to this)
uvicorn tvd.api.main:app --reload    # http://127.0.0.1:8000/docs
```

Output: `data/evidence/<job_id>/<violation_id>/{candidate.json, clip.mp4, still_1..3.jpg, plate.jpg}` and `job.json`.
Choose rules with `--modules red_light,illegal_turn,wrong_way,speeding,illegal_stop` (default: all). Add `--plate-weights data/models/plate/license-plate-finetune-v1s.pt` to read plates.

## Dashboard (web UI)

```bash
cd web && npm install && npm run build && cd ..        # once, or after UI changes
TVD_DEVICE=mps uvicorn tvd.api.main:app --port 8000    # then open http://127.0.0.1:8000
```
- **Footage**: upload a video and choose **Plate reading** or **Violations** (violations needs a calibration in `calibrations/`). Shows live progress. Scans are grouped by what they look for.
- **Job result (violations)**: the video with flagged vehicles marked, and a card per flagged vehicle with its plate when readable.
- **Job result (plates)**: each plate with its best crop, read text, width, frame agreement, and an annotated video. Click a plate to jump to it.
- **Review queue / detail**: clip, stills, measurement, and Confirm / Reject (with reason) / Cannot determine, with history.
- Dev mode with hot reload: `cd web && npm run dev` (port 5173, proxies `/api` to 8000).
- Job files live in `data/jobs/<id>/`; uploads in `data/raw/uploads/`.

## Status vs. SDD

| Subsystem | State |
|---|---|
| S1 Ingest | File reader done. RTSP reader written but untested; deferred until after M4 |
| S2 Calibration | Homography and validation done; OpenCV editor (`tools/calibrate.py`) is a stopgap for the web editor |
| S3 Detection and tracking | YOLO (COCO) and ByteTrack done. **TODO:** fine-tune for minibus, Bajaj and handcart; RF-DETR adapter |
| S4 Violation logic | Red light, illegal turn, wrong-way, speeding, illegal stop and dedup done, with unit tests. Red light, illegal turn, wrong-way and illegal stop run on real clips (see Code map). **TODO:** speeding on footage with known distances; false-alarm rate on normal traffic |
| S5 Plate recognition | Grammar, fusion, synthetic generator and plate reading done; violation scans in the dashboard attach the flagged vehicle's plate when it is at least 50 px wide and reads the same over several frames. **TODO:** fine-tune OCR on unified plates; confirm grammar. Legacy registration number read and validated (18/22 exact on Addis footage, `data/plate_test/addis/`); legacy code/region/colour not read |
| S6 Evidence | Clip, stills, face blur and SHA-256 done |
| S7 API | File-backed review, export and stats done. **TODO:** PostgreSQL, auth, roles, retention (after M4) |
| S8 Dashboard | Jobs (upload/progress), plate results and the review queue done. **TODO:** calibration editor, stats page, login |
| S9 Evaluation | Ground-truth CSV import, matching and precision/recall done (`tools/evaluate.py`, `tvd/evaluation/`). First set: 9 Pensacola red-light clips in `data/eval/pensacola/`. **TODO:** normal-traffic footage for false-alarm rate; other violation types |

## Footage notes

- Pick fixed, elevated cameras with a **visible signal head** for red-light tests. If the signal head isn't visible, annotate the phases by hand into a CSV and pass `--signal-csv` (research-only fallback, SDD 3.6).
- Start recordings during **green**, so the start of the first red phase is observed.
- Speed: there is no surveyed ground truth for online footage. Calibrate from lane widths and dashed-line lengths, and report speeds as screening estimates ± U only.
- Foreign footage has foreign plates. Test Ethiopian OCR separately on still photos and synthetic plates (`python -m tvd.alpr.synth`).
- Record every source (URL, date, terms) in `data/raw/SOURCES.csv`. Don't redistribute the recordings.

## Plate-only test

```bash
uv pip install "fast-plate-ocr[onnx]"
curl -L -o data/models/plate/license-plate-finetune-v1s.pt \
  https://huggingface.co/morsetechlab/yolov11-license-plate-detection/resolve/main/license-plate-finetune-v1s.pt   # AGPL-3.0
python tools/plate_test.py data/raw/agh/*.avi --gt data/raw/agh/VQ_KT_AGH_PARGING_LOT.csv \
       --no-grammar --device mps --preview data/plate_test --json data/plate_test/results.json
```

AGH Parking Database (Poland, https://qoe.agh.edu.pl/parking-database/, free for research, cite the paper):
the first run on 6 videos read 6/6 plates exactly (42/42 characters). Plates were 80–110 px wide, and single
frames were read correctly 96.3% of the time, so combining reads across a track fixed the remaining errors.
