"""Synthetic driving-episode generator (for bootstrapping the temporal model).

Each episode is a 2 Hz multivariate time series of the six risk signals, built
from randomly placed driving events with realistic *causal structure*:

    distraction / phone use  -> lane drift a few seconds later (often)
    drowsiness               -> slow build-up, later lane drift
    lead vehicle approach    -> proximity + closing speed ramp up; an impaired
                                driver reacts LATE, so risk keeps climbing

The label for a window ending at step t is the fused risk (from `RiskEngine`) at t + horizon.

IMPORTANT: this is scaffolding to get a working model and to validate the pipeline.
For the final report, retrain on real logged sessions (`training/export_sessions.py`)
or on features extracted from public datasets, and say so in the paper.
"""
from __future__ import annotations

import numpy as np

from config import FEATURE_NAMES, PredictionConfig, RiskConfig
from risk_engine.prediction import window_features_batch
from risk_engine.risk_score import RiskEngine

IDX = {n: i for i, n in enumerate(FEATURE_NAMES)}


def _pulse(n, start, dur, peak, rise, fall):
    t = np.arange(n, dtype=np.float32)
    up = np.clip((t - start) / max(rise, 1e-3), 0, 1)
    down = np.clip((start + dur + fall - t) / max(fall, 1e-3), 0, 1)
    x = np.minimum(up, down)
    return peak * x * x * (3 - 2 * x)


def make_episode(rng: np.random.RandomState, steps: int = 600) -> np.ndarray:
    F = np.zeros((steps, len(FEATURE_NAMES)), np.float32)
    n_events = rng.poisson(steps / 2 / 9)
    for _ in range(n_events):
        s = rng.randint(0, steps - 10)
        kind = rng.choice(["distraction", "phone", "drowsy", "approach"], p=[0.3, 0.2, 0.2, 0.3])
        if kind == "distraction":
            dur, peak = rng.randint(4, 20), rng.uniform(0.5, 0.95)
            F[:, IDX["distraction"]] += _pulse(steps, s, dur, peak, rng.uniform(2, 5), rng.uniform(3, 8))
            if rng.rand() < 0.6:
                F[:, IDX["lane"]] += _pulse(steps, s + rng.randint(4, 10), dur, peak * rng.uniform(.5, .9), 6, 8)
        elif kind == "phone":
            dur, peak = rng.randint(6, 28), rng.uniform(0.5, 0.95)
            F[:, IDX["phone"]] += _pulse(steps, s, dur, peak, rng.uniform(3, 8), rng.uniform(3, 8))
            F[:, IDX["distraction"]] += _pulse(steps, s, dur, 0.6 * peak, 4, 6)
            if rng.rand() < 0.6:
                F[:, IDX["lane"]] += _pulse(steps, s + rng.randint(6, 14), dur, peak * .7, 8, 8)
        elif kind == "drowsy":
            dur, peak = rng.randint(30, 100), rng.uniform(0.4, 0.95)
            F[:, IDX["drowsiness"]] += _pulse(steps, s, dur, peak, rng.uniform(20, 60), rng.uniform(8, 20))
            if rng.rand() < 0.5:
                F[:, IDX["lane"]] += _pulse(steps, s + rng.randint(20, 50), dur // 2, peak * .6, 10, 10)
        else:  # approach: impaired drivers brake later, so the hazard lasts longer
            impaired = float(np.max(F[min(s + 2, steps - 1), [IDX["drowsiness"], IDX["distraction"], IDX["phone"]]]))
            ramp = rng.uniform(6, 18)
            hold = rng.uniform(2, 6) + (rng.uniform(4, 14) if impaired > 0.45 else 0.0)
            peak = rng.uniform(0.6, 1.0)
            F[:, IDX["proximity"]] += _pulse(steps, s, hold, peak, ramp, rng.uniform(4, 10))
            F[:, IDX["closing_speed"]] += _pulse(steps, s - 2, hold * .7, peak * rng.uniform(.5, .95), ramp * .8, 5)
    F += np.abs(rng.randn(*F.shape).astype(np.float32)) * 0.02
    F += 0.04 * rng.rand(1, F.shape[1]).astype(np.float32)
    # gentle smoothing so it looks like the real (EMA-filtered) signals
    k = np.array([.25, .5, .25], np.float32)
    F = np.stack([np.convolve(np.pad(F[:, j], 1, mode="edge"), k, mode="valid") for j in range(F.shape[1])], 1)
    return np.clip(F, 0, 1)


def windows_from_episode(F, engine, seq_len, horizon):
    risk = engine.score_array(F)
    T = len(F)
    idx = np.arange(seq_len - 1, T - horizon)
    W = np.stack([F[i - seq_len + 1:i + 1] for i in idx])
    R = np.stack([risk[i - seq_len + 1:i + 1] for i in idx])
    y = risk[idx + horizon] / 100.0
    return W.astype(np.float32), R.astype(np.float32), y.astype(np.float32)


def build_dataset(n_episodes=200, seed=0, steps=600, pred_cfg: PredictionConfig | None = None,
                  risk_cfg: RiskConfig | None = None) -> dict:
    pc = pred_cfg or PredictionConfig()
    eng = RiskEngine(risk_cfg or RiskConfig())
    rng = np.random.RandomState(seed)
    Ws, Rs, ys, eps = [], [], [], []
    for e in range(n_episodes):
        W, R, y = windows_from_episode(make_episode(rng, steps), eng, pc.seq_len, pc.horizon_steps)
        Ws.append(W); Rs.append(R); ys.append(y); eps.append(np.full(len(y), e))
    W, R, y, ep = np.concatenate(Ws), np.concatenate(Rs), np.concatenate(ys), np.concatenate(eps)
    return {"X_seq": W, "R": R, "y": y, "episode": ep, "X_tab": window_features_batch(W, R)}
