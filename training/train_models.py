"""Train + compare all future-risk predictors.

    python -m training.train_models                       # synthetic data, ~2-4 min on CPU
    python -m training.train_models --data datasets/sessions.npz   # real logged windows

Models: persistence (risk stays the same), linear trend, Random Forest, PyTorch LSTM.
Saves: models/lstm/lstm_risk.pt, models/risk_model/rf_baseline.joblib, docs/metrics.json
"""
from __future__ import annotations

import argparse
import json
import time

import joblib
import numpy as np
from sklearn.ensemble import RandomForestRegressor

from config import MODELS_DIR, PredictionConfig, ROOT
from risk_engine.risk_score import level_rank, level_for
from training.synthetic_data import build_dataset

HIGH_T = 51.0        # 'HIGH or worse'
CRIT_T = 76.0


def metrics(y_true, y_pred):
    """y in 0-1 scale -> report in risk points (0-100)."""
    yt, yp = y_true * 100, np.clip(y_pred, 0, 1) * 100
    err = yp - yt
    ss_res, ss_tot = (err ** 2).sum(), ((yt - yt.mean()) ** 2).sum()
    out = {"mae": float(np.abs(err).mean()), "rmse": float(np.sqrt((err ** 2).mean())),
           "r2": float(1 - ss_res / ss_tot)}
    for name, thr in (("high", HIGH_T), ("critical", CRIT_T)):
        t, p = yt >= thr, yp >= thr
        tp = float((t & p).sum())
        out[f"{name}_precision"] = tp / max(1.0, float(p.sum()))
        out[f"{name}_recall"] = tp / max(1.0, float(t.sum()))
    return out


def trend_predict(R, horizon_steps):
    n = 8
    x = np.arange(n, dtype=np.float32)
    x = x - x.mean()
    y = R[:, -n:]
    slope = (x * (y - y.mean(1, keepdims=True))).sum(1) / (x ** 2).sum()
    return (y[:, -1] + slope * horizon_steps) / 100.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", type=int, default=240)
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--data", default="")
    ap.add_argument("--no-lstm", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    pc = PredictionConfig()

    if args.data:
        d = dict(np.load(args.data))
    else:
        print(f"Generating {args.episodes} synthetic episodes ...")
        d = build_dataset(args.episodes, seed=args.seed)
    ep = d["episode"]
    ue = np.unique(ep)
    rng = np.random.RandomState(args.seed)
    rng.shuffle(ue)
    n = len(ue)
    tr_e, va_e, te_e = ue[: int(.7 * n)], ue[int(.7 * n): int(.85 * n)], ue[int(.85 * n):]
    sel = lambda es: np.isin(ep, es)
    tr, va, te = sel(tr_e), sel(va_e), sel(te_e)
    print(f"windows  train {tr.sum()}  val {va.sum()}  test {te.sum()}")

    results = {}
    results["persistence"] = metrics(d["y"][te], d["R"][te][:, -1] / 100.0)
    results["linear_trend"] = metrics(d["y"][te], trend_predict(d["R"][te], pc.horizon_steps))

    # ---- Random forest baseline ------------------------------------------------
    t0 = time.time()
    rf = RandomForestRegressor(n_estimators=60, max_depth=12, min_samples_leaf=8, n_jobs=-1, random_state=0)
    sub = np.where(tr)[0][::2]
    rf.fit(d["X_tab"][sub], d["y"][sub])
    results["random_forest"] = metrics(d["y"][te], rf.predict(d["X_tab"][te]))
    results["random_forest"]["train_s"] = time.time() - t0
    (MODELS_DIR / "risk_model").mkdir(parents=True, exist_ok=True)
    joblib.dump(rf, MODELS_DIR / "risk_model" / "rf_baseline.joblib", compress=6)
    print("random_forest", {k: round(v, 3) for k, v in results["random_forest"].items()})

    # ---- LSTM ------------------------------------------------------------------
    if not args.no_lstm:
        import torch
        import torch.nn as nn
        from models.lstm.model import RiskLSTM, save_model
        torch.manual_seed(args.seed)
        torch.set_num_threads(max(1, torch.get_num_threads()))
        model = RiskLSTM()
        opt = torch.optim.Adam(model.parameters(), lr=2e-3)
        sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=2)
        Xtr, ytr = torch.from_numpy(d["X_seq"][tr]), torch.from_numpy(d["y"][tr])
        Xva, yva = torch.from_numpy(d["X_seq"][va]), torch.from_numpy(d["y"][va])
        lossf = nn.SmoothL1Loss(beta=0.05)
        best, best_state, t0 = 1e9, None, time.time()
        for epoch in range(args.epochs):
            model.train()
            perm = torch.randperm(len(Xtr))
            tot = 0.0
            for i in range(0, len(perm), 512):
                b = perm[i:i + 512]
                opt.zero_grad()
                loss = lossf(model(Xtr[b]), ytr[b])
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
                tot += loss.item() * len(b)
            model.eval()
            with torch.no_grad():
                val = float(torch.abs(model(Xva) - yva).mean()) * 100
            sched.step(val)
            if val < best:
                best, best_state = val, {k: v.clone() for k, v in model.state_dict().items()}
            print(f"epoch {epoch + 1:2d}/{args.epochs}  train_loss {tot / len(perm):.5f}  val_MAE {val:.2f}  ({time.time() - t0:.0f}s)")
        model.load_state_dict(best_state)
        model.eval()
        with torch.no_grad():
            pred = model(torch.from_numpy(d["X_seq"][te])).numpy()
        results["lstm"] = metrics(d["y"][te], pred)
        results["lstm"]["train_s"] = time.time() - t0
        (MODELS_DIR / "lstm").mkdir(parents=True, exist_ok=True)
        save_model(model, MODELS_DIR / "lstm" / "lstm_risk.pt",
                   meta={"seq_len": pc.seq_len, "horizon_s": pc.horizon_s, "data": args.data or "synthetic",
                         "test_mae": results["lstm"]["mae"]})
        print("lstm", {k: round(v, 3) for k, v in results["lstm"].items()})

    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    meta = {"data": args.data or f"synthetic ({args.episodes} episodes)", "horizon_s": pc.horizon_s,
            "seq_len": pc.seq_len, "test_windows": int(te.sum()), "unit": "risk points (0-100)"}
    (out / "metrics.json").write_text(json.dumps({"meta": meta, "results": results}, indent=2))
    print("\nModel comparison on held-out episodes (MAE in risk points, lower is better)")
    for k, v in results.items():
        print(f"  {k:14s} MAE {v['mae']:5.2f}  RMSE {v['rmse']:5.2f}  R2 {v['r2']:.3f}  "
              f"crit-recall {v['critical_recall']:.2f}  crit-prec {v['critical_precision']:.2f}")


if __name__ == "__main__":
    main()
