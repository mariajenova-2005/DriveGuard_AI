"""Feature fusion: merges driver + road signals into one smoothed feature vector.

Asymmetric smoothing (fast attack, slow decay) keeps the risk score from
flickering on single noisy frames while still reacting quickly to real danger.
"""
from __future__ import annotations

import math

from config import FEATURE_NAMES
from pipeline.signals import DriverResult, RoadResult, Signals


class FeatureFusion:
    def __init__(self, tau_up: float = 0.30, tau_down: float = 1.20):
        self.tau_up = tau_up
        self.tau_down = tau_down
        self._state = {n: 0.0 for n in FEATURE_NAMES}
        self._last_t = None

    def reset(self):
        self._state = {n: 0.0 for n in FEATURE_NAMES}
        self._last_t = None

    def update(self, driver: DriverResult, road: RoadResult, t: float) -> Signals:
        raw = {
            "drowsiness": driver.drowsiness,
            "distraction": driver.distraction,
            "phone": driver.phone,
            "lane": road.lane,
            "proximity": road.proximity,
            "closing_speed": road.closing_speed,
        }
        return self.update_raw(raw, t)

    def update_raw(self, raw: dict, t: float) -> Signals:
        dt = 0.066 if self._last_t is None else max(1e-3, min(1.0, t - self._last_t))
        self._last_t = t
        for name in FEATURE_NAMES:
            x = float(raw.get(name, 0.0))
            cur = self._state[name]
            tau = self.tau_up if x > cur else self.tau_down
            alpha = 1.0 - math.exp(-dt / tau)
            self._state[name] = cur + alpha * (x - cur)
        return Signals(**{k: float(min(1.0, max(0.0, v))) for k, v in self._state.items()})
