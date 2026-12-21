"""Offline SHAP analysis of the learned future-risk model (for the report / viva).

Usage:
    python -m explainability.shap_analysis                 # uses saved baseline + synthetic data
    python -m explainability.shap_analysis --data datasets/windows.npz

Outputs (in docs/):
    shap_global.png     mean(|SHAP|) per input signal
    shap_summary.json   the same numbers as JSON
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from config import FEATURE_NAMES, ROOT
from risk_engine.prediction import BASELINE_PATH, window_feature_names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="")
    ap.add_argument("--samples", type=int, default=400)
    ap.add_argument("--out", default=str(ROOT / "docs"))
    args = ap.parse_args()

    try:
        import joblib
        import shap
    except ImportError as exc:
        raise SystemExit(f"Missing dependency: {exc}. Run: pip install shap joblib matplotlib")

    if not BASELINE_PATH.exists():
        raise SystemExit("Train the baseline first: python -m training.train_models")
    rf = joblib.load(BASELINE_PATH)

    if args.data:
        X = np.load(args.data)["X_tab_test"]
    else:
        from training.synthetic_data import build_dataset
        X = build_dataset(n_episodes=30, seed=123)["X_tab"]
    X = X[np.random.RandomState(0).choice(len(X), min(args.samples, len(X)), replace=False)]

    explainer = shap.TreeExplainer(rf)
    sv = explainer.shap_values(X)                 # (N, n_engineered_features)
    names = window_feature_names()

    # Aggregate engineered features (last/mean/min/max/slope) back to their base signal.
    per_signal = {}
    for base in FEATURE_NAMES + ["risk"]:
        idx = [i for i, n in enumerate(names) if n.startswith(base + ":")]
        per_signal[base] = float(np.abs(sv[:, idx]).sum(axis=1).mean())
    total = sum(per_signal.values()) or 1.0
    per_signal = {k: v / total for k, v in sorted(per_signal.items(), key=lambda kv: -kv[1])}

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "shap_summary.json").write_text(json.dumps(per_signal, indent=2))
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(6, 3.6))
        ax.barh(list(per_signal)[::-1], [v * 100 for v in per_signal.values()][::-1], color="#2f8f83")
        ax.set_xlabel("Share of mean |SHAP| (%)")
        ax.set_title("What drives the predicted future risk")
        fig.tight_layout()
        fig.savefig(out / "shap_global.png", dpi=150)
        print("Saved", out / "shap_global.png")
    except ImportError:
        print("matplotlib not installed; skipped plot")
    print(json.dumps(per_signal, indent=2))


if __name__ == "__main__":
    main()
