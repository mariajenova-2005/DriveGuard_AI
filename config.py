"""Central configuration for DriveGuard AI.

Everything tunable lives here. Values can be overridden with environment
variables (see `Settings.from_env`) so the same code runs on a laptop, in
Docker, or on an embedded board without edits.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS_DIR = ROOT / "models"

# Order matters: this is the input order for the LSTM / baseline model.
FEATURE_NAMES = ["drowsiness", "distraction", "phone", "lane", "proximity", "closing_speed"]

# Human-readable names used in explanations and the dashboard.
FEATURE_LABELS = {
    "drowsiness": "Drowsiness",
    "distraction": "Driver distraction",
    "phone": "Phone usage",
    "lane": "Lane deviation",
    "proximity": "Vehicle proximity",
    "closing_speed": "Closing speed",
}

LEVELS = ["LOW", "MODERATE", "HIGH", "CRITICAL"]


@dataclass
class RiskConfig:
    # Weights of the context-aware fusion model (must sum to 1.0).
    weights: dict = field(default_factory=lambda: {
        "drowsiness": 0.25,
        "distraction": 0.20,
        "phone": 0.15,
        "lane": 0.20,
        "proximity": 0.20,
    })
    # Extra risk when an impaired driver meets a road hazard (0-1 scale of the score).
    interaction_gain: float = 0.12
    # Upper bound (inclusive) of each level, on the 0-100 score.
    low_max: float = 30.0
    moderate_max: float = 50.0
    high_max: float = 75.0


@dataclass
class PredictionConfig:
    sample_hz: float = 2.0        # the temporal model sees the world at 2 Hz
    seq_len: int = 20             # 20 samples @ 2 Hz = 10 s of history
    horizon_s: float = 3.0        # predict risk 3 s ahead
    backend: str = "auto"         # auto | lstm | baseline | trend

    @property
    def horizon_steps(self) -> int:
        return int(round(self.horizon_s * self.sample_hz))


@dataclass
class AlertConfig:
    speak_moderate: bool = True                 # gentle voice at MODERATE (set False for visual-only)
    cooldown_s: dict = field(default_factory=lambda: {
        "MODERATE": 20.0, "HIGH": 8.0, "CRITICAL": 4.0, "PREDICTIVE": 15.0})
    raise_after_s: float = 0.4                  # level must persist this long before escalating
    lower_after_s: float = 1.5                  # ... and this long before de-escalating
    predictive_delta: float = 10.0              # predicted-current gap that triggers an early warning
    server_tts: bool = False                    # speak on the server with pyttsx3


@dataclass
class VisionConfig:
    yolo_model: str = "yolov8n.pt"              # auto-downloaded by Ultralytics on first run
    yolo_conf: float = 0.35
    yolo_imgsz: int = 640
    detect_every_n: int = 2                     # run YOLO on every n-th frame, reuse in between
    face_model_path: str = str(MODELS_DIR / "face_landmarker.task")
    road_focal_ratio: float = 0.87              # focal length ~ ratio * frame width (60 deg HFOV)
    camera_offset_px: float = 0.0               # lateral offset of the road camera from car centre
    ego_moving: str = "auto"                    # auto | always | never
    max_stream_width: int = 640


@dataclass
class Settings:
    risk: RiskConfig = field(default_factory=RiskConfig)
    prediction: PredictionConfig = field(default_factory=PredictionConfig)
    alerts: AlertConfig = field(default_factory=AlertConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    database_url: str = f"sqlite:///{ROOT / 'driveguard.db'}"
    driver_source: str = "0"                    # camera index, file path or RTSP url
    road_source: str = ""                       # empty = driver-only mode
    target_fps: float = 15.0
    autostart: str = ""                         # "", "simulate" or "camera"
    log_hz: float = 2.0                         # DB logging rate (matches the 2 Hz predictor)

    @classmethod
    def from_env(cls) -> "Settings":
        s = cls()
        e = os.environ.get
        s.database_url = e("DATABASE_URL", s.database_url)
        s.driver_source = e("DRIVER_SOURCE", s.driver_source)
        s.road_source = e("ROAD_SOURCE", s.road_source)
        s.autostart = e("AUTOSTART", s.autostart)
        s.target_fps = float(e("TARGET_FPS", s.target_fps))
        s.vision.yolo_model = e("YOLO_MODEL", s.vision.yolo_model)
        s.vision.detect_every_n = int(e("DETECT_EVERY_N", s.vision.detect_every_n))
        s.vision.ego_moving = e("EGO_MOVING", s.vision.ego_moving)
        s.vision.camera_offset_px = float(e("CAMERA_OFFSET_PX", s.vision.camera_offset_px))
        s.prediction.backend = e("PREDICTOR", s.prediction.backend)
        s.alerts.server_tts = e("SERVER_TTS", "0") == "1"
        s.alerts.speak_moderate = e("SPEAK_MODERATE", "1") == "1"
        return s
