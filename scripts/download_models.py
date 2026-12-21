"""Pre-download the third-party models so the first camera session starts instantly.

    python scripts/download_models.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from computer_vision.driver_detection import ensure_face_model  # noqa: E402
from config import Settings  # noqa: E402

s = Settings.from_env()
print("MediaPipe face landmarker ->", ensure_face_model(s.vision.face_model_path))
from ultralytics import YOLO  # noqa: E402
YOLO(s.vision.yolo_model)
print("YOLO weights ready:", s.vision.yolo_model)

from computer_vision.gesture import ensure_hand_model  # noqa: E402
from config import MODELS_DIR  # noqa: E402
print("MediaPipe hand model ->", ensure_hand_model(str(MODELS_DIR / "hand_landmarker.task")))
