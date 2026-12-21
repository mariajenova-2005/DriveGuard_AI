"""Temporal risk prediction.

Backends (chosen automatically, best available first):
    lstm      PyTorch LSTM trained on 10 s windows            (models/lstm/lstm_risk.pt)
    baseline  Random-forest on engineered window statistics   (models/risk_model/rf_baseline.joblib)
    trend     Linear extrapolation of the recent risk curve   (no training needed)

The predictor is sampled at 2 Hz. It keeps the last `seq_len` feature vectors and
forecasts the fused risk `horizon_s` seconds ahead.
"""
from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from config import FEATURE_NAMES, MODELS_DIR, PredictionConfig, RiskConfig
from risk_engine.risk_score import level_for

LSTM_PATH = MODELS_DIR / "lstm" / "lstm_risk.pt"
BASELINE_PATH = MODELS_DIR / "risk_model" / "rf_baseline.joblib"


def window_features(window: np.ndarray, risk_hist: np.ndarray) -> np.ndarray:
    """Engineered statistics for tree models. window: (T, 6), risk_hist: (T,)."""
    T = window.shape[0]
    t = np.arange(T, dtype=np.float32)
    t = (t - t.mean()) / (t.std() + 1e-6)

    def slope(y):
        return float((t * (y - y.mean())).mean())

    feats = []
    for j in range(window.shape[1]):
        col = window[:, j]
        feats += [col[-1], col.mean(), col.min(), col.max(), slope(col)]
    feats += [risk_hist[-1] / 100.0, slope(risk_hist / 100.0)]
    return np.array(feats, dtype=np.float32)


def window_feature_names() -> list:
    names = []
    for n in FEATURE_NAMES:
        names += [f"{n}:last", f"{n}:mean", f"{n}:min", f"{n}:max", f"{n}:slope"]
    return names + ["risk:last", "risk:slope"]


@dataclass
class Prediction:
    predicted_score: float
    current_score: float
    horizon_s: float
    backend: str
    ready: bool
    trend: str = "stable"
    predicted_level: str = "LOW"
    reasons: list = field(default_factory=list)

    @property
    def delta(self) -> float:
        return self.predicted_score - self.current_score

    def as_dict(self) -> dict:
        return {
            "predicted_score": round(self.predicted_score, 2),
            "predicted_level": self.predicted_level,
            "delta": round(self.delta, 2),
            "horizon_s": self.horizon_s,
            "trend": self.trend,
            "backend": self.backend,
            "ready": self.ready,
            "reasons": self.reasons,
        }


class RiskPredictor:
    def __init__(self, cfg: PredictionConfig | None = None, risk_cfg: RiskConfig | None = None):
        self.cfg = cfg or PredictionConfig()
        self.risk_cfg = risk_cfg or RiskConfig()
        self.feats = deque(maxlen=self.cfg.seq_len)
        self.risks = deque(maxlen=self.cfg.seq_len)
        self._last_sample_t = None
        self._latest = None
        self._lstm = None
        self._rf = None
        self.backend = "trend"
        self._load()

    # ------------------------------------------------------------------ setup
    def _load(self):
        want = self.cfg.backend
        if want in ("auto", "lstm") and LSTM_PATH.exists():
            try:
                import torch
                from models.lstm.model import load_model
                self._lstm = load_model(LSTM_PATH)
                self._torch = torch
                self.backend = "lstm"
                return
            except Exception as exc:  # torch missing or bad weights -> fall through
                print(f"[predictor] LSTM unavailable ({exc}); trying baseline")
        if want in ("auto", "lstm", "baseline") and BASELINE_PATH.exists():
            try:
                import joblib
                self._rf = joblib.load(BASELINE_PATH)
                self.backend = "baseline"
                return
            except Exception as exc:
                print(f"[predictor] baseline unavailable ({exc}); using trend")
        self.backend = "trend"

    def reset(self):
        self.feats.clear()
        self.risks.clear()
        self._last_sample_t = None
        self._latest = None

    # ------------------------------------------------------------------ update
    def update(self, t: float, features: np.ndarray, risk_now: float) -> Prediction:
        """Call every frame; the model itself only runs at `sample_hz`."""
        period = 1.0 / self.cfg.sample_hz
        if self._last_sample_t is None or t - self._last_sample_t >= period:
            self._last_sample_t = t
            self.feats.append(np.asarray(features, dtype=np.float32))
            self.risks.append(float(risk_now))
            self._latest = self._predict(risk_now)
        elif self._latest is not None:
            self._latest.current_score = float(risk_now)   # keep the "now" value fresh
        return self._latest or Prediction(risk_now, risk_now, self.cfg.horizon_s, self.backend, False,
                                          predicted_level=level_for(risk_now, self.risk_cfg))

    # ------------------------------------------------------------------ inference
    def _padded_window(self):
        arr = np.stack(self.feats)
        rk = np.array(self.risks, dtype=np.float32)
        need = self.cfg.seq_len - len(arr)
        if need > 0:  # edge-pad the front with the oldest sample
            arr = np.concatenate([np.repeat(arr[:1], need, axis=0), arr])
            rk = np.concatenate([np.repeat(rk[:1], need), rk])
        return arr, rk

    def _predict(self, risk_now: float) -> Prediction:
        ready = len(self.feats) >= max(4, self.cfg.seq_len // 4)
        window, rk = self._padded_window()
        if not ready:
            pred = risk_now
        elif self.backend == "lstm":
            with self._torch.no_grad():
                x = self._torch.from_numpy(window[None]).float()
                pred = float(self._lstm(x).item()) * 100.0
        elif self.backend == "baseline":
            pred = float(self._rf.predict(window_features(window, rk)[None])[0]) * 100.0
        else:
            n = min(len(rk), 8)
            y = rk[-n:]
            x = np.arange(n, dtype=np.float32)
            m = np.polyfit(x, y, 1)[0] if n >= 3 else 0.0
            pred = float(y[-1] + m * self.cfg.horizon_steps)
        pred = float(np.clip(pred, 0.0, 100.0))
        delta = pred - risk_now
        trend = "rising" if delta > 5 else "falling" if delta < -5 else "stable"
        return Prediction(pred, risk_now, self.cfg.horizon_s, self.backend, ready, trend,
                          level_for(pred, self.risk_cfg))

    # ------------------------------------------------------------------ helpers for explanations
    def recent_window(self):
        if not self.feats:
            return None
        return self._padded_window()[0]


def window_features_batch(W: np.ndarray, R: np.ndarray) -> np.ndarray:
    """Vectorised `window_features`. W: (N, T, 6), R: (N, T) risk 0-100 -> (N, 32)."""
    N, T, F = W.shape
    t = np.arange(T, dtype=np.float32)
    t = (t - t.mean()) / (t.std() + 1e-6)

    def slope(Y):                                    # Y: (..., T)
        return (t * (Y - Y.mean(axis=-1, keepdims=True))).mean(axis=-1)

    cols = []
    for j in range(F):
        c = W[:, :, j]
        cols += [c[:, -1], c.mean(1), c.min(1), c.max(1), slope(c)]
    cols += [R[:, -1] / 100.0, slope(R / 100.0)]
    return np.stack(cols, axis=1).astype(np.float32)
