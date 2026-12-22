"""Video readers (SDD 3.2). Every frame carries its source index and container time."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Iterator, Optional

import cv2

from tvd.core.types import Frame

log = logging.getLogger(__name__)


class VideoReader(ABC):
    @abstractmethod
    def open(self) -> None: ...

    @abstractmethod
    def read(self) -> Optional[Frame]: ...

    @abstractmethod
    def fps(self) -> float: ...

    @abstractmethod
    def close(self) -> None: ...

    def frames(self, stride: int = 1) -> Iterator[Frame]:
        """Yield every `stride`-th frame. fps_eff = fps / stride (FR-006)."""
        self.open()
        try:
            while (f := self.read()) is not None:
                if f.idx % stride == 0:
                    yield f
        finally:
            self.close()


class FileReader(VideoReader):
    """MP4/MKV/AVI via OpenCV/FFmpeg (FR-001). Time from container PTS (FR-004)."""

    def __init__(self, path: str):
        self.path = path
        self.cap: Optional[cv2.VideoCapture] = None
        self._idx = -1
        self._fps = 0.0

    def open(self) -> None:
        self.cap = cv2.VideoCapture(self.path)
        if not self.cap.isOpened():
            raise IOError(f"cannot open video {self.path}")
        self._fps = self.cap.get(cv2.CAP_PROP_FPS) or 0.0
        if self._fps <= 0:
            log.warning("container reports no fps; assuming 25")
            self._fps = 25.0
        self._idx = -1

    def read(self) -> Optional[Frame]:
        assert self.cap is not None
        ok, img = self.cap.read()
        if not ok:
            return None
        self._idx += 1
        pts_ms = self.cap.get(cv2.CAP_PROP_POS_MSEC)
        # Some containers return 0 for PTS; fall back to idx / fps for constant-rate sources.
        t = pts_ms / 1000.0 if pts_ms > 0 or self._idx == 0 else self._idx / self._fps
        return Frame(idx=self._idx, t=t, image=img)

    def fps(self) -> float:
        return self._fps

    def frame_count(self) -> int:
        assert self.cap is not None
        return int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None


class RtspReader(FileReader):
    """Live stream with exponential back-off reconnect (FR-002). Deferred after M4.

    Uses wall time only as a fallback when the stream has no usable PTS.
    """

    def __init__(self, url: str, max_attempts: int = 10):
        super().__init__(url)
        self.max_attempts = max_attempts
        self._t0: Optional[float] = None

    def read(self) -> Optional[Frame]:
        delay = 1.0
        for attempt in range(self.max_attempts + 1):
            f = super().read() if self.cap is not None else None
            if f is not None:
                return f
            if attempt == self.max_attempts:
                break
            log.warning("stream read failed, reconnecting in %.0fs (attempt %d)", delay, attempt + 1)
            time.sleep(delay)
            delay = min(delay * 2, 30.0)
            self.close()
            try:
                idx = self._idx
                self.open()
                self._idx = idx  # keep indices monotonic across reconnects
            except IOError:
                continue
        log.error("stream interrupted after %d attempts", self.max_attempts)
        return None


def reference_frame(path: str, at_s: float = 1.0):
    """Grab one frame for the calibration editor."""
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, at_s * 1000)
    ok, img = cap.read()
    cap.release()
    if not ok:
        raise IOError(f"cannot read frame from {path}")
    return img
