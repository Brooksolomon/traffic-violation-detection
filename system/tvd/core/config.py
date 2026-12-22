"""Every tunable threshold of the pipeline, in one place, grouped by stage.
Defaults come from SDD chapter 3; values changed after tests on real footage say so in a comment."""
from dataclasses import dataclass


@dataclass
class Config:
    # detection / tracking (SDD 3.4, 3.5)
    det_score_threshold: float = 0.25
    track_max_age_s: float = 1.5
    # signal (SDD 3.6)
    signal_majority_window_s: float = 0.2
    signal_min_dwell_s: float = 0.2
    signal_min_contrast: float = 40.0  # V-channel difference lit vs. unlit
    # red light (SDD 3.7)
    red_grace_s: float = 0.5
    # a crossing counts only if the vehicle stays beyond the line and really moved
    # (guards against box jitter when a nearer vehicle hides the bottom of a stopped one)
    red_confirm_pre_s: float = 0.5
    red_confirm_post_s: float = 1.0
    red_min_travel_boxw: float = 0.2
    # wrong way (SDD 3.8)
    wrong_way_min_path_m: float = 8.0
    wrong_way_min_path_px_per_boxw: float = 1.5
    wrong_way_angle_deg: float = 120.0
    wrong_way_min_time_s: float = 1.0
    wrong_way_merge_gap_s: float = 3.0  # wrong-way flags in one lane this close together are one event
    # speed (SDD 3.9)
    speed_max_gap_s: float = 0.3
    speed_min_fps: float = 25.0
    speed_sigma_pos_m: float = 0.15
    # illegal stop (SDD 3.10)
    stop_eps_mps: float = 0.5
    stop_eps_boxw_per_s: float = 0.02
    stop_window_s: float = 1.0
    stop_merge_iou: float = 0.5
    stop_merge_gap_s: float = 2.0
    # also test a point this far up the box, so a car whose bumper sits on the zone's edge counts
    stop_foot_inset_frac: float = 0.15
    # plate reads attached to a violation (SDD 3.11)
    plate_max_frames: int = 30       # frames per flagged vehicle to try, largest box first
    # Narrower plates are found but not read. On UK CCTV (yellow-box clips) a 54 px plate read the same
    # text in 24 of 24 frames; plates of 25-43 px gave a different text almost every frame.
    plate_min_width_px: float = 50.0
    # Mean character confidence a frame's read needs. A motion-blurred 50 px plate read a different
    # text every frame at 0.30-0.46; the sharp 54 px plate read at 1.00.
    plate_min_char_conf: float = 0.6
    # dedup (SDD 3.13)
    dedup_gap_s: float = 2.0
    # evidence (SDD 3.12)
    clip_pre_s: float = 5.0
    clip_post_s: float = 5.0


DEFAULT = Config()
