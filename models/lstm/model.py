"""LSTM used for future-risk forecasting."""
from __future__ import annotations

import torch
import torch.nn as nn

from config import FEATURE_NAMES


class RiskLSTM(nn.Module):
    """(batch, seq_len, 6 features) -> (batch,) future risk in [0, 1]."""

    def __init__(self, n_features: int = len(FEATURE_NAMES), hidden: int = 64,
                 layers: int = 2, dropout: float = 0.15):
        super().__init__()
        self.cfg = dict(n_features=n_features, hidden=hidden, layers=layers, dropout=dropout)
        self.lstm = nn.LSTM(n_features, hidden, num_layers=layers, batch_first=True,
                            dropout=dropout if layers > 1 else 0.0)
        self.head = nn.Sequential(nn.Linear(hidden, 32), nn.ReLU(), nn.Linear(32, 1), nn.Sigmoid())

    def forward(self, x):
        out, _ = self.lstm(x)
        return self.head(out[:, -1]).squeeze(-1)


def save_model(model: RiskLSTM, path, meta: dict | None = None):
    torch.save({"cfg": model.cfg, "state": model.state_dict(), "meta": meta or {}}, path)


def load_model(path) -> RiskLSTM:
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    model = RiskLSTM(**ckpt["cfg"])
    model.load_state_dict(ckpt["state"])
    model.eval()
    return model
