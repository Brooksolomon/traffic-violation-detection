"""Stage 2: what is in each frame (SDD S3).

detector.py  vehicles in one frame (YOLO)
motion.py    moving blobs instead, for thermal cameras where YOLO sees nothing
tracker.py   the same vehicle across frames (ByteTrack) -> Track
signal.py    the traffic light's colour, from the region drawn in the calibration
"""
