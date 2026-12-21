"""Driver-side analysis: MediaPipe face landmarks -> EAR / MAR / head pose -> driver signals."""
from __future__ import annotations

import math
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from computer_vision.distraction import DistractionEstimator
from computer_vision.drowsiness import DrowsinessEstimator, face_ears, mouth_aspect_ratio
from computer_vision.phone_detection import PhoneUsageEstimator
from pipeline.signals import Detection, DriverResult

FACE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
                  "face_landmarker/float16/latest/face_landmarker.task")

# Landmark ids used for head pose (MediaPipe FaceMesh topology)
_POSE_IDS = [1, 152, 33, 263, 61, 291]   # nose tip, chin, eye outer (img-left/right), mouth (img-left/right)
# Generic 3D face model, camera convention (x right, y down, z away from camera), millimetres
_POSE_MODEL = np.array([
    [0.0, 0.0, 0.0],
    [0.0, 330.0, 65.0],
    [-225.0, -170.0, 135.0],
    [225.0, -170.0, 135.0],
    [-150.0, 150.0, 125.0],
    [150.0, 150.0, 125.0],
], dtype=np.float64)


def head_pose(points_px: np.ndarray, w: int, h: int):
    """points_px: (6, 2) image points for _POSE_IDS -> (yaw, pitch, roll) in degrees, or None.

    Yaw > 0: face turned toward image right. Pitch > 0: looking up. 0/0 = facing the camera.
    """
    import cv2
    f = float(w)
    cam = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], dtype=np.float64)
    ok, rvec, tvec = cv2.solvePnP(_POSE_MODEL, points_px.astype(np.float64), cam, np.zeros(4),
                                  flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok or tvec[2, 0] <= 0:
        return None
    R, _ = cv2.Rodrigues(rvec)
    fwd = R @ np.array([0.0, 0.0, -1.0])           # where the nose points, in camera frame
    yaw = math.degrees(math.atan2(fwd[0], -fwd[2]))
    pitch = math.degrees(math.atan2(-fwd[1], math.hypot(fwd[0], fwd[2])))
    right = R @ np.array([1.0, 0.0, 0.0])
    roll = math.degrees(math.atan2(right[1], right[0]))
    return yaw, pitch, roll


@dataclass
class FaceObservation:
    present: bool = False
    ear: float | None = None
    mar: float | None = None
    yaw: float | None = None
    pitch: float | None = None
    roll: float | None = None
    bbox: tuple | None = None
    landmarks_px: np.ndarray | None = None


def ensure_face_model(path: str) -> str:
    p = Path(path)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        print(f"[driver] downloading MediaPipe face model to {p} ...")
        try:
            urllib.request.urlretrieve(FACE_MODEL_URL, p)
        except Exception as exc:
            raise RuntimeError(
                f"Could not download {FACE_MODEL_URL}. Download it manually and save it as {p}.") from exc
    return str(p)


class FaceTracker:
    """Thin wrapper around the MediaPipe Tasks FaceLandmarker (video mode)."""

    def __init__(self, model_path: str):
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        self._mp = mp
        opts = vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=ensure_face_model(model_path)),
            running_mode=vision.RunningMode.VIDEO, num_faces=1,
            min_face_detection_confidence=0.5, min_tracking_confidence=0.5)
        self._lm = vision.FaceLandmarker.create_from_options(opts)
        self._last_ms = -1

    def process(self, frame_bgr, t: float) -> FaceObservation:
        import cv2
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        ts = max(int(t * 1000), self._last_ms + 1)      # MediaPipe needs strictly increasing timestamps
        self._last_ms = ts
        res = self._lm.detect_for_video(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb), ts)
        if not res.face_landmarks:
            return FaceObservation()
        lm = np.array([[p.x * w, p.y * h] for p in res.face_landmarks[0]], dtype=np.float32)
        pose = head_pose(lm[_POSE_IDS], w, h)
        x1, y1 = lm.min(axis=0)
        x2, y2 = lm.max(axis=0)
        return FaceObservation(True, face_ears(lm), mouth_aspect_ratio(lm),
                               *(pose if pose else (None, None, None)),
                               bbox=(float(x1), float(y1), float(x2), float(y2)), landmarks_px=lm)


class DriverAnalyzer:
    """Runs the three driver estimators and returns normalised signals + details."""

    def __init__(self):
        self.drowsy = DrowsinessEstimator()
        self.distract = DistractionEstimator()
        self.phone = PhoneUsageEstimator()

    def reset(self):
        self.drowsy.reset()
        self.distract.reset()
        self.phone.reset()

    def update(self, t: float, face: FaceObservation, phones: list[Detection], ego_moving: bool) -> DriverResult:
        d_score, d_det = self.drowsy.update(t, face.ear if face.present else None, face.mar)
        yaw, pitch = (face.yaw, face.pitch) if face.present and face.yaw is not None else (None, None)
        s_score, s_det = self.distract.update(t, yaw, pitch)
        p_score, p_det = self.phone.update(t, phones, face.bbox, ego_moving)
        return DriverResult(d_score, s_score, p_score, {**d_det, **s_det, **p_det})
