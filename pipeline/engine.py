"""DriveGuardEngine: one `step()` = one full pass of the pipeline.

    frames -> driver analysis + road analysis -> feature fusion -> risk score
           -> temporal prediction -> explanation -> adaptive alert -> telemetry
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import cv2
import numpy as np

from alerts.alert_manager import AlertManager
from computer_vision.gesture import CONNECTIONS, GESTURE_INFO, GestureController
from config import MODELS_DIR, Settings
from explainability.explainer import explain_now, explain_trend
from pipeline.signals import DriverResult, RoadResult, jsonable
from pipeline.simulation import ScenarioSimulator
from risk_engine.feature_fusion import FeatureFusion
from risk_engine.prediction import RiskPredictor
from risk_engine.risk_score import RiskEngine

_LEVEL_BGR = {"LOW": (120, 200, 90), "MODERATE": (60, 200, 240), "HIGH": (50, 140, 240), "CRITICAL": (60, 60, 240)}


@dataclass
class StepOutput:
    telemetry: dict
    driver_frame: np.ndarray | None
    road_frame: np.ndarray | None


class DriveGuardEngine:
    def __init__(self, settings: Settings, mode: str = "simulate"):
        self.s = settings
        self.mode = mode
        self.fusion = FeatureFusion()
        self.risk = RiskEngine(settings.risk)
        self.predictor = RiskPredictor(settings.prediction, settings.risk)
        self.alerts = AlertManager(settings.alerts)
        self._fps = 0.0
        self._last = None
        self._frame_i = 0
        self.sim = ScenarioSimulator() if mode == "simulate" else None
        self.gestures = GestureController()
        self.gestures.set_status(False, 'simulated mode: no camera (click a gesture card or press keys 1-6)')
        self.hands = None
        self._hand_lm = None
        self.face = self.driver = self.road = self.detector = None
        if mode == "camera":
            self._init_cv()
        elif mode == "browser":
            from computer_vision.driver_detection import DriverAnalyzer
            self.driver = DriverAnalyzer()
            self.gestures.set_status(True, "browser hand tracking")

    # ------------------------------------------------------------------ setup
    def _init_cv(self):
        from computer_vision.driver_detection import DriverAnalyzer, FaceTracker
        from computer_vision.object_detection import ObjectDetector
        from computer_vision.road_analysis import RoadAnalyzer
        v = self.s.vision
        self.face = FaceTracker(v.face_model_path)
        self.detector = ObjectDetector(v.yolo_model, v.yolo_conf, v.yolo_imgsz)
        self.driver = DriverAnalyzer()
        self.road = RoadAnalyzer(v, self.detector)
        self._phones = []
        try:
            from computer_vision.gesture import HandTracker
            self.hands = HandTracker(str(MODELS_DIR / 'hand_landmarker.task'))
            self.gestures.set_status(True, 'ready')
        except Exception as exc:
            print('[gesture] HAND TRACKING DISABLED:', exc)
            self.gestures.set_status(False, str(exc)[:300])

    def reset(self):
        self.fusion.reset()
        self.predictor.reset()
        self.alerts.reset()
        self.gestures.reset()
        if self.sim:
            self.sim.reset()
        if self.driver:
            self.driver.reset()
        if self.road:
            self.road.reset()

    # ------------------------------------------------------------------ main step
    def step(self, t: float, driver_frame=None, road_frame=None) -> StepOutput:
        self._frame_i += 1
        if self.mode == "simulate":
            raw, details = self.sim.raw(t)
            driver_frame = self.sim.driver_frame(raw, details)
            road_frame = self.sim.road_frame(raw, details)
            signals = self.fusion.update_raw(raw, t)
        else:
            driver_res, road_res = self._analyse(t, driver_frame, road_frame)
            details = {**driver_res.details, **road_res.details}
            signals = self.fusion.update(driver_res, road_res, t)

        if self.hands is not None and driver_frame is not None:
            self._hand_lm = self.hands.process(driver_frame, t)
            hh, ww = driver_frame.shape[:2]
            self.gestures.update(t, self._hand_lm, ww / hh)
        return self._finish(t, signals, details, driver_frame, road_frame)

    def step_browser(self, t: float, obs: dict) -> StepOutput:
        """One pass driven by measurements (EAR/MAR/head pose) sent by the browser's face tracker."""
        from computer_vision.driver_detection import FaceObservation
        self._frame_i += 1
        present = bool(obs.get("present"))
        f = lambda k: (None if obs.get(k) is None else float(obs[k]))
        face = FaceObservation(present, f("ear"), f("mar"), f("yaw"), f("pitch"), f("roll"))
        drv = self.driver.update(t, face, [], True)
        details = {**drv.details, "ego_moving": True, "lane_detected": False, "cv_engine": obs.get("engine") or "browser"}
        signals = self.fusion.update(drv, RoadResult(), t)
        return self._finish(t, signals, details, None, None)

    def _finish(self, t, signals, details, driver_frame, road_frame) -> StepOutput:
        assessment = self.risk.assess(signals)
        explanation = explain_now(assessment, details)
        pred = self.predictor.update(t, signals.to_array(), assessment.score)
        pred.reasons = explain_trend(self.predictor.recent_window()) if pred.trend == "rising" else []
        alert = self.alerts.update(t, assessment, explanation, pred)

        if self._last is not None:
            inst = 1.0 / max(1e-3, t - self._last)
            self._fps = inst if self._fps == 0 else 0.9 * self._fps + 0.1 * inst
        self._last = t

        telemetry = jsonable({
            "t": round(time.time(), 3), "mode": self.mode, "fps": round(self._fps, 1),
            "signals": signals.as_dict(), "details": details,
            "risk": assessment.as_dict(), "prediction": pred.as_dict(),
            "explanation": explanation, "alert": alert.as_dict(),
            "gesture": self.gestures.state(time.time()),
        })
        return StepOutput(telemetry, self._annotate(driver_frame, telemetry, "driver"),
                          self._annotate(road_frame, telemetry, "road"))

    # ------------------------------------------------------------------ camera mode
    def _analyse(self, t, driver_frame, road_frame):
        from computer_vision.object_detection import PHONE_CLASS
        moving = True
        road_res = RoadResult()
        self._dets_road, self._lane = [], None
        if road_frame is not None:
            road_res, self._dets_road, self._lane = self.road.process(road_frame, t)
            moving = self.road.ego.moving
        elif self.s.vision.ego_moving == "never":
            moving = False
        driver_res = DriverResult()
        self._face_obs = None
        if driver_frame is not None:
            self._face_obs = self.face.process(driver_frame, t)
            if self._frame_i % max(1, self.s.vision.detect_every_n) == 1 or self.s.vision.detect_every_n <= 1:
                self._phones = self.detector.detect(driver_frame, PHONE_CLASS)
            driver_res = self.driver.update(t, self._face_obs, self._phones, moving)
        return driver_res, road_res

    # ------------------------------------------------------------------ drawing
    def _annotate(self, frame, tel, which):
        if frame is None:
            return None
        img = frame.copy()
        if self.mode == "camera":
            if which == "road":
                for d in getattr(self, "_dets_road", []):
                    x1, y1, x2, y2 = (int(v) for v in d.xyxy)
                    cv2.rectangle(img, (x1, y1), (x2, y2), (0, 220, 255), 2)
                    cv2.putText(img, f"{d.label} #{d.track_id}", (x1, max(12, y1 - 5)),
                                cv2.FONT_HERSHEY_SIMPLEX, .5, (0, 220, 255), 1)
                if getattr(self, "_lane", None) is not None:
                    from computer_vision.lane_detection import LaneDetector
                    LaneDetector.draw(img, self._lane)
            else:
                from computer_vision.overlay import draw_face
                draw_face(img, getattr(self, "_face_obs", None), tel["details"])
                for p in getattr(self, "_phones", []):
                    x1, y1, x2, y2 = (int(v) for v in p.xyxy)
                    cv2.rectangle(img, (x1, y1), (x2, y2), (0, 140, 255), 2)
        if which == "driver" and self.mode == "camera":
            lm = self._hand_lm
            if lm is not None:
                hh, ww = img.shape[:2]
                pts = [(int(x * ww), int(y * hh)) for x, y in lm]
                for a, b in CONNECTIONS:
                    cv2.line(img, pts[a], pts[b], (247, 92, 168), 2)
                for p_ in pts:
                    cv2.circle(img, p_, 4, (255, 255, 255), -1)
                g = tel["gesture"]["current"]
                if g:
                    cv2.putText(img, GESTURE_INFO[g][1], (pts[0][0] - 30, max(20, pts[0][1] - 20)),
                                cv2.FONT_HERSHEY_SIMPLEX, .7, (255, 120, 200), 2)
            gs = tel["gesture"]["tracking"]
            msg, col = (("HAND TRACKING OFF - see dashboard", (60, 60, 240)) if not gs["ok"]
                        else ("hand OK", (120, 220, 120)) if gs["hand"]
                        else ("show your hand (40-60 cm, palm to camera)", (60, 200, 240)))
            cv2.putText(img, msg, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, .55, col, 2)
        lvl = tel["risk"]["level"]
        cv2.rectangle(img, (0, img.shape[0] - 26), (img.shape[1], img.shape[0]), (20, 20, 20), -1)
        cv2.putText(img, f"risk {tel['risk']['score']:.0f}  {lvl}", (8, img.shape[0] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, .55, _LEVEL_BGR[lvl], 2)
        return img
