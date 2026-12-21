"""Drowsiness estimation from Eye Aspect Ratio (EAR) and Mouth Aspect Ratio (MAR).

No black box: the score is built from three interpretable cues
    * continuous eye-closure time (micro-sleep)          -> strongest cue
    * PERCLOS, fraction of the last 10 s with eyes shut   -> gradual fatigue
    * yawning (MAR high for > 1 s), counted over 60 s     -> supporting cue
The EAR threshold adapts to each driver (calibrated on the first seconds of open eyes).
"""
from __future__ import annotations

from collections import deque

import numpy as np

from pipeline.signals import clip01

# MediaPipe FaceMesh landmark indices: p1(outer), p2, p3, p4(inner), p5, p6
RIGHT_EYE = [33, 160, 158, 133, 153, 144]
LEFT_EYE = [362, 385, 387, 263, 373, 380]
# Inner lip: three vertical pairs and the mouth corners
MOUTH_V = [(81, 178), (13, 14), (311, 402)]
MOUTH_H = (78, 308)


def _d(a, b):
    return float(np.linalg.norm(np.asarray(a) - np.asarray(b)))


def eye_aspect_ratio(pts) -> float:
    """pts: 6 (x, y) points ordered p1..p6."""
    p1, p2, p3, p4, p5, p6 = pts
    return (_d(p2, p6) + _d(p3, p5)) / (2.0 * _d(p1, p4) + 1e-6)


def mouth_aspect_ratio(lm) -> float:
    """lm: indexable landmarks in pixel coordinates."""
    v = np.mean([_d(lm[a], lm[b]) for a, b in MOUTH_V])
    return float(v / (_d(lm[MOUTH_H[0]], lm[MOUTH_H[1]]) + 1e-6))


def face_ears(lm) -> float:
    right = eye_aspect_ratio([lm[i] for i in RIGHT_EYE])
    left = eye_aspect_ratio([lm[i] for i in LEFT_EYE])
    return (right + left) / 2.0


class DrowsinessEstimator:
    def __init__(self, calib_s: float = 5.0, closed_ratio: float = 0.72, min_closed_ear: float = 0.12,
                 yawn_mar: float = 0.6, yawn_min_s: float = 1.0, perclos_window_s: float = 10.0):
        self.calib_s = calib_s
        self.closed_ratio = closed_ratio
        self.min_closed_ear = min_closed_ear
        self.yawn_mar = yawn_mar
        self.yawn_min_s = yawn_min_s
        self.perclos_window_s = perclos_window_s
        self.reset()

    def reset(self):
        self._t0 = None
        self._open = deque()            # (t, ear) of open-eye samples, last 60 s
        self.baseline_ear = 0.30
        self._base0 = None              # baseline right after calibration (floor for later drift)
        self._closed_since = None
        self._hist = deque()            # (t, closed)
        self._yawn_since = None
        self._yawns = deque()           # completion times
        self._blinks = deque()          # times of normal blinks (0.05-0.5 s)
        self._micro = deque()           # times of micro-sleeps (>= 0.5 s)
        self._yawn_counted = False
        self._last_t = None

    @property
    def ear_threshold(self) -> float:
        return max(self.min_closed_ear, self.closed_ratio * self.baseline_ear)

    @property
    def calibrating(self) -> bool:
        return self._t0 is not None and (self._last_t or 0) - self._t0 < self.calib_s

    def update(self, t: float, ear: float | None, mar: float | None) -> tuple[float, dict]:
        if ear is None:                       # face lost: hold state, decay nothing
            return self._score(t, closed_s=0.0, closed=False, yawning=False, face=False)
        if self._t0 is None:
            self._t0 = t
        self._last_t = t
        calibrating = t - self._t0 < self.calib_s
        # --- adaptive baseline: learns YOUR open-eye EAR (any eye shape), then keeps adapting slowly ----
        if ear > 0.10 and (calibrating or ear >= self.ear_threshold):
            self._open.append((t, ear))
            while self._open and t - self._open[0][0] > 60.0:
                self._open.popleft()
            if len(self._open) >= 8:
                vals = [e for _, e in self._open]
                base = float(np.percentile(vals, 70 if calibrating else 75))   # percentile ignores blinks
                if not calibrating and self._base0 is not None:
                    base = max(base, 0.8 * self._base0)                        # never drift down with droopy eyes
                self.baseline_ear = base
        if not calibrating and self._base0 is None and len(self._open) >= 8:   # learned
            self._base0 = self.baseline_ear
        # until the baseline is learned only an obviously shut eye counts as closed (no false alarms at start)
        learned = self._base0 is not None
        closed = ear < (self.ear_threshold if learned else self.min_closed_ear)
        prev_since = self._closed_since
        if closed:
            self._closed_since = prev_since if prev_since is not None else t
        else:
            self._closed_since = None
            if prev_since is not None and learned:       # an eye-closure just ended
                dur = t - prev_since
                if dur >= 0.5:
                    self._micro.append(t)
                elif dur >= 0.04:
                    self._blinks.append(t)
        closed_s = 0.0 if self._closed_since is None else t - self._closed_since

        yawning = mar is not None and mar > self.yawn_mar
        if yawning:
            self._yawn_since = self._yawn_since if self._yawn_since is not None else t
            if t - self._yawn_since >= self.yawn_min_s and not self._yawn_counted:
                self._yawns.append(t)
                self._yawn_counted = True
        else:
            self._yawn_since = None
            self._yawn_counted = False
        return self._score(t, closed_s, closed, yawning and self._yawn_since is not None
                           and t - self._yawn_since >= self.yawn_min_s, True, ear, mar)

    def _score(self, t, closed_s, closed, yawning, face, ear=None, mar=None):
        self._hist.append((t, closed))
        while self._hist and t - self._hist[0][0] > self.perclos_window_s:
            self._hist.popleft()
        while self._yawns and t - self._yawns[0] > 60.0:
            self._yawns.popleft()
        while self._blinks and t - self._blinks[0] > 60.0:
            self._blinks.popleft()
        while self._micro and t - self._micro[0] > 120.0:
            self._micro.popleft()
        perclos = float(np.mean([c for _, c in self._hist])) if self._hist else 0.0

        closure_score = clip01(closed_s / 1.5)
        perclos_score = clip01(perclos / 0.35)
        yawn_score = clip01((len(self._yawns) + (1 if yawning else 0)) / 3.0)
        blended = 0.55 * perclos_score + 0.25 * yawn_score + 0.20 * closure_score
        score = clip01(max(closure_score, blended))
        return score, {
            "ear": None if ear is None else round(ear, 3), "mar": None if mar is None else round(mar, 3),
            "ear_threshold": round(self.ear_threshold, 3), "eye_closed_s": round(closed_s, 2),
            "perclos": round(perclos, 3), "yawning": bool(yawning), "yawns_60s": len(self._yawns),
            "baseline_ear": round(self.baseline_ear, 3), "calibrating": bool(self.calibrating),
            "blinks_per_min": len(self._blinks), "microsleeps": len(self._micro),
        }
