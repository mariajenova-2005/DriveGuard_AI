"""Turn logged dashboard sessions into a training set for the temporal model.

    python -m training.export_sessions --out datasets/sessions.npz
    python -m training.train_models --data datasets/sessions.npz

Each session is one 'episode'. The target is the fused risk `horizon` seconds after the window.
Sessions are logged at 2 Hz, so they line up with the predictor's sample rate. Record at least
~10 sessions of a few minutes each (different drivers/conditions) before trusting the numbers.
"""
from __future__ import annotations

import argparse

import numpy as np

from backend.database import crud
from backend.database.session import init_db
from config import FEATURE_NAMES, PredictionConfig, RiskConfig, Settings
from risk_engine.prediction import window_features_batch
from risk_engine.risk_score import RiskEngine
from training.synthetic_data import windows_from_episode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="datasets/sessions.npz")
    ap.add_argument("--db", default=Settings.from_env().database_url)
    ap.add_argument("--min-minutes", type=float, default=1.0)
    args = ap.parse_args()
    init_db(args.db)
    pc, eng = PredictionConfig(), RiskEngine(RiskConfig())
    Ws, Rs, ys, eps = [], [], [], []
    for s in crud.list_sessions(10000):
        rows = crud.timeline(s["id"], 10 ** 6)
        if len(rows) < args.min_minutes * 60 * pc.sample_hz:
            continue
        F = np.array([[r[n] for n in FEATURE_NAMES] for r in rows], dtype=np.float32)
        W, R, y = windows_from_episode(F, eng, pc.seq_len, pc.horizon_steps)
        Ws.append(W); Rs.append(R); ys.append(y); eps.append(np.full(len(y), s["id"]))
    if not Ws:
        raise SystemExit("No sessions long enough. Record more with the dashboard first.")
    W, R, y, ep = map(np.concatenate, (Ws, Rs, ys, eps))
    np.savez_compressed(args.out, X_seq=W, R=R, y=y, episode=ep, X_tab=window_features_batch(W, R))
    print(f"Saved {len(y)} windows from {len(Ws)} sessions to {args.out}")


if __name__ == "__main__":
    main()
