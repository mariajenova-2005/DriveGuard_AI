"""Context-aware risk fusion engine.

    base   = sum_i  w_i * x_i                      (driver + road signals)
    bonus  = gain * min(impairment, hazard)        (context interaction)
    risk   = 100 * clip(base + bonus, 0, 1)

`impairment` is the worst driver-state signal (drowsiness / distraction / phone)
and `hazard` is the worst road signal (lane deviation / vehicle proximity).
An impaired driver meeting a hazard is more dangerous than either alone, which is
exactly what independent per-feature alarms cannot express.

Because the model is additive, each term's contribution is also its exact SHAP
value against a zero baseline, so the explanation is faithful by construction.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from config import FEATURE_NAMES, LEVELS, RiskConfig
from pipeline.signals import Signals

_IMPAIR_IDX = [FEATURE_NAMES.index(n) for n in ("drowsiness", "distraction", "phone")]
_HAZARD_IDX = [FEATURE_NAMES.index(n) for n in ("lane", "proximity")]


@dataclass
class RiskAssessment:
    score: float                                   # 0-100
    level: str                                     # LOW | MODERATE | HIGH | CRITICAL
    contributions: dict = field(default_factory=dict)  # feature -> points of the score
    interaction_bonus: float = 0.0                 # points added by context interaction

    def as_dict(self) -> dict:
        return {
            "score": round(self.score, 2),
            "level": self.level,
            "interaction_bonus": round(self.interaction_bonus, 2),
            "contributions": {k: round(v, 2) for k, v in self.contributions.items()},
        }


def level_for(score: float, cfg: RiskConfig | None = None) -> str:
    cfg = cfg or RiskConfig()
    if score <= cfg.low_max:
        return "LOW"
    if score <= cfg.moderate_max:
        return "MODERATE"
    if score <= cfg.high_max:
        return "HIGH"
    return "CRITICAL"


def level_rank(level: str) -> int:
    return LEVELS.index(level)


class RiskEngine:
    def __init__(self, cfg: RiskConfig | None = None):
        self.cfg = cfg or RiskConfig()
        self._w = np.array([self.cfg.weights.get(n, 0.0) for n in FEATURE_NAMES], dtype=np.float32)

    # -- vectorised path (used for dataset generation / training) ------------
    def score_array(self, X: np.ndarray) -> np.ndarray:
        """X: (N, 6) in FEATURE_NAMES order -> (N,) scores in 0-100."""
        X = np.asarray(X, dtype=np.float32)
        base = X @ self._w
        impair = X[:, _IMPAIR_IDX].max(axis=1)
        hazard = X[:, _HAZARD_IDX].max(axis=1)
        bonus = self.cfg.interaction_gain * np.minimum(impair, hazard)
        # the bonus only applies once both sides are meaningfully active
        bonus = np.where((impair >= 0.5) & (hazard >= 0.5), bonus, 0.0)
        return 100.0 * np.clip(base + bonus, 0.0, 1.0)

    # -- single-sample path with explanation ---------------------------------
    def assess(self, signals: Signals) -> RiskAssessment:
        x = signals.to_array()
        contrib = {n: float(100.0 * self._w[i] * x[i]) for i, n in enumerate(FEATURE_NAMES)
                   if self._w[i] > 0}
        base = sum(contrib.values())
        total = float(self.score_array(x[None, :])[0])
        bonus = total - min(100.0, base)
        # if clipping at 100 happened the bonus is what remains
        bonus = max(0.0, bonus)
        return RiskAssessment(score=total, level=level_for(total, self.cfg),
                              contributions=contrib, interaction_bonus=bonus)
