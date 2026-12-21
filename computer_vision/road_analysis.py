"""Road-side analysis: lane deviation, vehicle proximity, closing speed, traffic controls.

Distance uses a pinhole model, d = f * H_real / h_pixels, with typical real-world heights.
It is an *estimate*: calibrate `road_focal_ratio` for your camera (see README).
"""
from __future__ import annotations

import cv2
import numpy as np

from computer_vision.lane_detection import LaneDetector
from computer_vision.object_detection import ROAD_CLASSES, ObjectDetector, SimpleTracker
from config import VisionConfig
from pipeline.signals import Detection, RoadResult, clip01

REAL_HEIGHT_M = {"car": 1.5, "truck": 3.0, "bus": 3.1, "motorcycle": 1.4, "bicycle": 1.5, "person": 1.7}
OBSTACLES = set(REAL_HEIGHT_M)


class EgoMotion:
    """Crude 'is the car moving?' from frame-to-frame change of the road view."""

    def __init__(self, mode: str = "auto"):
        self.mode = mode
        self._prev = None
        self._ema = 0.0
        self.moving = mode != "never"

    def update(self, frame) -> bool:
        if self.mode == "always":
            return True
        if self.mode == "never":
            return False
        small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (96, 54)).astype(np.float32)
        if self._prev is not None:
            self._ema = 0.85 * self._ema + 0.15 * float(np.abs(small - self._prev).mean())
            self.moving = self._ema > (1.2 if self.moving else 2.0)   # hysteresis
        self._prev = small
        return self.moving


class RoadAnalyzer:
    def __init__(self, cfg: VisionConfig, detector: ObjectDetector | None = None):
        self.cfg = cfg
        self.detector = detector
        self.lane = LaneDetector(camera_offset_px=cfg.camera_offset_px)
        self.tracker = SimpleTracker()
        self.ego = EgoMotion(cfg.ego_moving)
        self._frame_i = 0
        self._dets: list[Detection] = []
        self._hist: dict[int, list] = {}
        self.last_lane = None

    def reset(self):
        self.lane.reset()
        self.tracker = SimpleTracker()
        self._hist.clear()
        self._dets = []

    # ------------------------------------------------------------------ helpers
    def _corridor(self, y: float, w: int, h: int, lane):
        """(x_left, x_right) of the ego corridor at image row y."""
        if lane is not None and lane.detected and lane.left and lane.right:
            xl = lane.left[0] * y + lane.left[1]
            xr = lane.right[0] * y + lane.right[1]
            m = 0.06 * (xr - xl)
            return xl - m, xr + m
        hy = 0.55 * h
        half = (0.06 + 0.34 * max(0.0, (y - hy) / (h - hy))) * w
        return w / 2 - half, w / 2 + half

    @staticmethod
    def _slope(points, window_s=1.2):
        pts = [p for p in points if points[-1][0] - p[0] <= window_s]
        if len(pts) < 4 or pts[-1][0] - pts[0][0] < 0.4:
            return 0.0
        t = np.array([p[0] for p in pts]) - pts[-1][0]
        d = np.array([p[1] for p in pts])
        return float(np.polyfit(t, d, 1)[0])      # m/s, negative = approaching

    # ------------------------------------------------------------------ main
    def process(self, frame, t: float):
        """Returns (RoadResult, detections, lane_result)."""
        h, w = frame.shape[:2]
        moving = self.ego.update(frame)
        lane = self.lane.detect(frame, t)
        self.last_lane = lane
        lane_risk = self.lane.risk(lane)

        self._frame_i += 1
        if self.detector is not None and (self._frame_i % max(1, self.cfg.detect_every_n) == 1
                                          or self.cfg.detect_every_n <= 1):
            self._dets = self.tracker.update(self.detector.detect(frame, ROAD_CLASSES), t)
        dets = self._dets

        focal = self.cfg.road_focal_ratio * w
        best = None
        for d in dets:
            if d.label not in OBSTACLES:
                continue
            x1, y1, x2, y2 = d.xyxy
            cx, yb = (x1 + x2) / 2, y2
            xl, xr = self._corridor(yb, w, h, lane)
            if not (xl <= cx <= xr) or yb < 0.5 * h:
                continue
            dist = focal * REAL_HEIGHT_M[d.label] / d.height
            hist = self._hist.setdefault(d.track_id, [])
            hist.append((t, dist))
            del hist[:-30]
            closing = -self._slope(hist)                       # m/s, positive = approaching
            ttc = dist / closing if closing > 0.5 else None
            dist_score = clip01((35.0 - dist) / (35.0 - 6.0)) * (1.0 if moving else 0.4)
            ttc_score = clip01((6.0 - ttc) / (6.0 - 1.5)) if ttc else 0.0
            if d.label == "person":
                dist_score = clip01((20.0 - dist) / (20.0 - 4.0)) * (1.0 if moving else 0.4)
            prox = max(0.85 * dist_score, ttc_score)
            cand = {"prox": prox, "dist": dist, "ttc": ttc, "closing": closing, "label": d.label, "det": d}
            if best is None or prox > best["prox"]:
                best = cand
        active_ids = {d.track_id for d in dets}
        for k in [k for k in self._hist if k not in active_ids]:
            del self._hist[k]

        # traffic controls (context only; also shown on the dashboard)
        controls = []
        for d in dets:
            if d.label == "stop sign":
                controls.append("stop sign")
            elif d.label == "traffic light":
                controls.append(self._light_colour(frame, d.xyxy) + " light")

        details = {"lane_detected": bool(lane.detected), "lane_offset": round(lane.offset, 3),
                   "ego_moving": bool(moving), "traffic_controls": controls,
                   "vehicles_ahead": sum(1 for d in dets if d.label in OBSTACLES)}
        prox, closing_norm = 0.0, 0.0
        if best:
            prox = best["prox"]
            closing_norm = clip01(max(0.0, best["closing"]) / 15.0)
            details.update({"nearest_distance_m": round(best["dist"], 1),
                            "ttc_s": None if best["ttc"] is None else round(best["ttc"], 2),
                            "closing_mps": round(max(0.0, best["closing"]), 1), "nearest_label": best["label"].capitalize()})
        return RoadResult(lane_risk, prox, closing_norm, details), dets, lane

    @staticmethod
    def _light_colour(frame, box) -> str:
        x1, y1, x2, y2 = (int(v) for v in box)
        roi = frame[max(0, y1):max(1, y2), max(0, x1):max(1, x2)]
        if roi.size == 0:
            return "unknown"
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        red = cv2.inRange(hsv, (0, 100, 120), (10, 255, 255)) | cv2.inRange(hsv, (170, 100, 120), (180, 255, 255))
        green = cv2.inRange(hsv, (40, 80, 120), (90, 255, 255))
        yellow = cv2.inRange(hsv, (15, 100, 120), (35, 255, 255))
        counts = {"red": int(red.sum()), "green": int(green.sum()), "yellow": int(yellow.sum())}
        best = max(counts, key=counts.get)
        return best if counts[best] > 0 else "unknown"
