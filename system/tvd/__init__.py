"""TVD: traffic violation detection from fixed-camera video.

Packages, in the order a video passes through them:

  ingest       read frames from a video file (or stream)
  calibration  per-camera geometry drawn by an operator: stop lines, lanes, zones, signal region
  perception   detect vehicles, track them across frames, read the traffic signal
  violations   one rule per violation type, applied to the tracks
  alpr         find and read number plates
  evidence     stills, clip, checksums and manifest for each flagged vehicle
  pipeline     ties the stages together for one video (pipeline/runner.py is the place to start)
  evaluation   compare flags with a hand-labelled answer sheet (precision / recall)
  api          web server: upload jobs, review queue, dashboard
  core         types, settings and geometry helpers shared by all of the above
"""
