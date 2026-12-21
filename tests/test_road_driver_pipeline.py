"""Road + driver analysers driven by fake detectors (no YOLO / MediaPipe needed)."""
import cv2
import numpy as np

from computer_vision.driver_detection import DriverAnalyzer, FaceObservation
from computer_vision.road_analysis import RoadAnalyzer
from config import VisionConfig
from pipeline.signals import Detection


class FakeDetector:
    """Yields one lead car whose box grows every call (we are closing in)."""

    def __init__(self):
        self.h = 60.0

    def detect(self, frame, classes):
        w = frame.shape[1]
        self.h *= 1.045
        bh = self.h
        cx, yb = w / 2, 0.62 * frame.shape[0] + bh * 0.55
        return [Detection("car", 0.9, (cx - bh * .65, yb - bh, cx + bh * .65, yb))]


def _road(w=640, h=360):
    img = np.full((h, w, 3), (70, 70, 70), np.uint8)
    hor = int(0.55 * h)
    cv2.line(img, (int(.15 * w), h), (int(.46 * w), hor), (255, 255, 255), 6)
    cv2.line(img, (int(.85 * w), h), (int(.54 * w), hor), (255, 255, 255), 6)
    return img


def test_closing_vehicle_raises_proximity_and_ttc():
    ra = RoadAnalyzer(VisionConfig(detect_every_n=1, ego_moving="always"), FakeDetector())
    img, t, first, res = _road(), 0.0, None, None
    for i in range(20):
        t += 0.1
        res, dets, lane = ra.process(img, t)
        if i == 5:
            first = res
    assert res.proximity > first.proximity
    assert res.closing_speed > 0.1 and res.details["closing_mps"] > 1
    assert res.details["ttc_s"] is not None and res.details["nearest_label"] == "Car"
    assert lane.detected


def test_parked_car_is_less_alarming_than_moving():
    def run(mode):
        ra = RoadAnalyzer(VisionConfig(detect_every_n=1, ego_moving=mode), FakeDetector())
        t = 0.0
        for _ in range(3):
            t += 0.1
            res, _, _ = ra.process(_road(), t)
        return res.proximity
    assert run("never") < run("always")


def test_vehicle_outside_corridor_ignored():
    class Side(FakeDetector):
        def detect(self, frame, classes):
            return [Detection("car", .9, (5, 200, 90, 300))]
    ra = RoadAnalyzer(VisionConfig(detect_every_n=1, ego_moving="always"), Side())
    res, _, _ = ra.process(_road(), 0.1)
    assert res.proximity == 0.0


def test_driver_analyzer_full_chain():
    da = DriverAnalyzer()
    t, res = 0.0, None
    face = lambda ear, yaw: FaceObservation(True, ear, 0.2, yaw, 0.0, 0.0, bbox=(200, 100, 320, 260))
    for _ in range(120):                                  # calibrate on a normal driver
        t += 0.05
        res = da.update(t, face(0.30, 0.0), [], True)
    assert res.drowsiness < 0.1 and res.distraction < 0.1 and res.phone == 0
    for _ in range(80):                                   # 4 s: eyes shut + looking away + phone
        t += 0.05
        res = da.update(t, face(0.05, 45.0), [Detection("cell phone", .8, (300, 150, 340, 230))], True)
    assert res.drowsiness > 0.9 and res.distraction > 0.9 and res.phone > 0.5
