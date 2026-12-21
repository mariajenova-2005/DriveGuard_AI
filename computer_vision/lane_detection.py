"""Classical lane detection: Canny -> ROI mask -> probabilistic Hough -> line fit.

Output is the vehicle's lateral offset from the lane centre, normalised so that
0 = centred and +/-1 = on a lane line (positive = drifting right).
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from pipeline.signals import clip01


@dataclass
class LaneResult:
    detected: bool = False
    offset: float = 0.0              # -1..1 (fraction of half lane width)
    confidence: float = 0.0
    left: tuple | None = None        # (m, c): x = m*y + c
    right: tuple | None = None
    width_px: float = 0.0
    eval_y: float = 0.0


class LaneDetector:
    def __init__(self, roi_top: float = 0.60, eval_y: float = 0.92, camera_offset_px: float = 0.0,
                 assumed_width_ratio: float = 0.55, smooth: float = 0.35, hold_frames: int = 12):
        self.roi_top = roi_top
        self.eval_y = eval_y
        self.camera_offset_px = camera_offset_px
        self.assumed_width_ratio = assumed_width_ratio
        self.smooth = smooth
        self.hold_frames = hold_frames
        self._left = None
        self._right = None
        self._missing = 0
        self._prev_offset = 0.0
        self._prev_t = None
        self.drift_rate = 0.0        # d|offset|/dt, positive = moving toward a line

    def reset(self):
        self.__init__(self.roi_top, self.eval_y, self.camera_offset_px, self.assumed_width_ratio,
                      self.smooth, self.hold_frames)

    # ------------------------------------------------------------------ core
    def detect(self, frame, t: float = 0.0) -> LaneResult:
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
        mask = np.zeros_like(edges)
        poly = np.array([[(0.02 * w, 0.95 * h), (0.40 * w, self.roi_top * h),
                          (0.60 * w, self.roi_top * h), (0.98 * w, 0.95 * h)]], dtype=np.int32)
        cv2.fillPoly(mask, poly, 255)
        lines = cv2.HoughLinesP(cv2.bitwise_and(edges, mask), 1, np.pi / 180, threshold=25,
                                minLineLength=int(0.07 * h), maxLineGap=int(0.06 * h))
        left_pts, right_pts = [], []
        if lines is not None:
            for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):   # shape differs between OpenCV 4 and 5
                if x2 == x1:
                    continue
                slope = (y2 - y1) / (x2 - x1)
                if abs(slope) < 0.35 or abs(slope) > 6:
                    continue
                length = float(np.hypot(x2 - x1, y2 - y1))
                mid_x = (x1 + x2) / 2
                if slope < 0 and mid_x < 0.55 * w:
                    left_pts.append((x1, y1, x2, y2, length))
                elif slope > 0 and mid_x > 0.45 * w:
                    right_pts.append((x1, y1, x2, y2, length))
        left = self._fit(left_pts)
        right = self._fit(right_pts)
        return self._resolve(left, right, w, h, t)

    @staticmethod
    def _fit(segs):
        if not segs:
            return None
        ys, xs, ws = [], [], []
        for x1, y1, x2, y2, L in segs:
            ys += [y1, y2]
            xs += [x1, x2]
            ws += [L, L]
        if len(set(ys)) < 2:
            return None
        m, c = np.polyfit(ys, xs, 1, w=ws)
        return float(m), float(c)

    def _blend(self, old, new):
        if old is None or new is None:
            return new
        a = self.smooth
        return (old[0] * (1 - a) + new[0] * a, old[1] * (1 - a) + new[1] * a)

    def _resolve(self, left, right, w, h, t) -> LaneResult:
        y = self.eval_y * h
        if left is None and right is None:
            self._missing += 1
            if self._missing > self.hold_frames or (self._left is None and self._right is None):
                self.drift_rate = 0.0
                return LaneResult(False, 0.0, 0.0)
            left, right = self._left, self._right          # hold last known lane
            conf = 0.3
        else:
            self._missing = 0
            left, right = self._blend(self._left, left), self._blend(self._right, right)
            self._left, self._right = left, right
            conf = 1.0 if (left and right) else 0.5

        assumed = self.assumed_width_ratio * w
        if left and right:
            xl, xr = left[0] * y + left[1], right[0] * y + right[1]
        elif left:
            xl = left[0] * y + left[1]
            xr = xl + assumed
        else:
            xr = right[0] * y + right[1]
            xl = xr - assumed
        width = xr - xl
        if not (0.15 * w < width < 0.95 * w):
            return LaneResult(False, 0.0, 0.0)
        centre = (xl + xr) / 2
        vehicle_x = w / 2 + self.camera_offset_px
        offset = float(np.clip((vehicle_x - centre) / (width / 2), -1.5, 1.5))
        # drift rate toward the nearest line
        if self._prev_t is not None and t > self._prev_t:
            dt = t - self._prev_t
            self.drift_rate = float(0.7 * self.drift_rate + 0.3 * (abs(offset) - abs(self._prev_offset)) / dt)
        self._prev_offset, self._prev_t = offset, t
        return LaneResult(True, offset, conf, left, right, width, y)

    # ------------------------------------------------------------------ risk
    def risk(self, res: LaneResult) -> float:
        if not res.detected:
            return 0.0
        static = clip01((abs(res.offset) - 0.30) / 0.70)
        drift = clip01(self.drift_rate / 1.0) * clip01(abs(res.offset) / 0.5)   # moving toward a line while already off-centre
        return clip01(static + 0.4 * drift) * (0.6 + 0.4 * res.confidence)

    @staticmethod
    def draw(frame, res: LaneResult):
        if not res.detected:
            return
        h = frame.shape[0]
        for ln in (res.left, res.right):
            if ln:
                y1, y2 = int(0.6 * h), int(0.95 * h)
                cv2.line(frame, (int(ln[0] * y1 + ln[1]), y1), (int(ln[0] * y2 + ln[1]), y2), (0, 255, 200), 3)
