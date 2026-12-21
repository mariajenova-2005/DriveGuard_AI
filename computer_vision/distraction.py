"""Distraction from head pose.

A driver is 'off-road' when the head is turned or tilted beyond a tolerance.
Short glances (mirror checks, < ~1 s) are forgiven; the score grows with how
long the driver keeps looking away. The neutral head pose is calibrated per
driver/camera placement during the first seconds.
"""
from __future__ import annotations

import numpy as np

from pipeline.signals import clip01


class DistractionEstimator:
    def __init__(self, yaw_limit: float = 25.0, pitch_down_limit: float = 20.0, pitch_up_limit: float = 25.0,
                 grace_s: float = 0.8, full_score_s: float = 3.5, calib_s: float = 5.0):
        self.yaw_limit = yaw_limit
        self.pitch_down_limit = pitch_down_limit
        self.pitch_up_limit = pitch_up_limit
        self.grace_s = grace_s
        self.full_score_s = full_score_s
        self.calib_s = calib_s
        self.reset()

    def reset(self):
        self._t0 = None
        self._calib = []
        self.yaw0 = 0.0
        self.pitch0 = 0.0
        self._off_since = None
        self._gap_since = None

    def update(self, t: float, yaw: float | None, pitch: float | None) -> tuple[float, dict]:
        face = yaw is not None
        if self._t0 is None:
            self._t0 = t
        if face:
            in_calib = t - self._t0 < self.calib_s
            if in_calib and abs(yaw) < 20 and abs(pitch) < 20:
                self._calib.append((yaw, pitch))
                if len(self._calib) >= 10:
                    self.yaw0 = float(np.median([c[0] for c in self._calib]))
                    self.pitch0 = float(np.median([c[1] for c in self._calib]))
            dy, dp = yaw - self.yaw0, pitch - self.pitch0
            excess = max(abs(dy) / self.yaw_limit,
                         (-dp) / self.pitch_down_limit if dp < 0 else dp / self.pitch_up_limit)
            off = excess > 1.0
        else:
            dy = dp = 0.0
            excess = 0.0
            off = True                       # no face for a while = not watching the road

        if off:
            self._off_since = self._off_since if self._off_since is not None else t
            self._gap_since = None
        elif self._off_since is not None:
            # tolerate a single dropped frame before resetting the timer
            self._gap_since = self._gap_since if self._gap_since is not None else t
            if t - self._gap_since > 0.25:
                self._off_since = None
                self._gap_since = None
        off_s = 0.0 if self._off_since is None else t - self._off_since

        if off_s <= self.grace_s:
            score = 0.25 * clip01(excess) if face else 0.0
        else:
            score = clip01(0.35 + 0.65 * (off_s - self.grace_s) / (self.full_score_s - self.grace_s))
            if not face:
                score = min(score, 0.85)     # occlusion is slightly less certain than a visible turn
        return score, {"yaw": round(dy, 1), "pitch": round(dp, 1), "off_road_s": round(off_s, 2),
                       "face_present": bool(face)}
