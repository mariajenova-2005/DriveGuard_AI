"""Shared data structures passed between pipeline stages."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

import numpy as np

from config import FEATURE_NAMES


@dataclass
class Signals:
    """Normalised (0-1) risk signals. 0 = no risk, 1 = maximum risk."""
    drowsiness: float = 0.0
    distraction: float = 0.0
    phone: float = 0.0
    lane: float = 0.0
    proximity: float = 0.0
    closing_speed: float = 0.0

    def to_array(self) -> np.ndarray:
        return np.array([getattr(self, n) for n in FEATURE_NAMES], dtype=np.float32)

    @classmethod
    def from_array(cls, arr) -> "Signals":
        return cls(**{n: float(v) for n, v in zip(FEATURE_NAMES, arr)})

    def as_dict(self) -> dict:
        return {k: round(float(v), 4) for k, v in asdict(self).items()}


@dataclass
class DriverResult:
    drowsiness: float = 0.0
    distraction: float = 0.0
    phone: float = 0.0
    details: dict = field(default_factory=dict)


@dataclass
class RoadResult:
    lane: float = 0.0
    proximity: float = 0.0
    closing_speed: float = 0.0
    details: dict = field(default_factory=dict)


@dataclass
class Detection:
    label: str
    conf: float
    xyxy: tuple           # (x1, y1, x2, y2) in pixels
    track_id: int = -1
    extra: dict = field(default_factory=dict)

    @property
    def center(self):
        x1, y1, x2, y2 = self.xyxy
        return ((x1 + x2) / 2, (y1 + y2) / 2)

    @property
    def height(self):
        return max(1.0, self.xyxy[3] - self.xyxy[1])


def clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def jsonable(obj: Any):
    """Recursively convert numpy types so the telemetry dict is JSON-safe."""
    if isinstance(obj, dict):
        return {k: jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.floating,)):
        return round(float(obj), 4)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, float):
        return round(obj, 4)
    return obj
