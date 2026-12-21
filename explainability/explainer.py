"""Real-time explanations.

1. `explain_now`   - why is the risk what it is?  Exact additive attribution
                     (equal to SHAP values for the linear fusion model) turned
                     into readable reasons with live measurements.
2. `explain_trend` - why is the risk about to change?  Looks at which signals
                     are rising over the last few seconds.
"""
from __future__ import annotations

import numpy as np

from config import FEATURE_LABELS, FEATURE_NAMES
from risk_engine.risk_score import RiskAssessment


def _detail_text(name: str, d: dict) -> str:
    try:
        if name == "drowsiness":
            if d.get("eye_closed_s", 0) > 0.4:
                return f"Eyes closed for {d['eye_closed_s']:.1f} s"
            if d.get("yawning"):
                return "Yawning"
            return f"Eye closure {100 * d.get('perclos', 0):.0f}% of the last 10 s"
        if name == "distraction":
            if not d.get("face_present", True):
                return "Face not visible"
            return f"Looking away for {d.get('off_road_s', 0):.1f} s (head turned {abs(d.get('yaw', 0)):.0f}°)"
        if name == "phone":
            return "Phone in use while driving" if d.get("ego_moving", True) else "Phone in hand"
        if name == "lane":
            side = "right" if d.get("lane_offset", 0) > 0 else "left"
            return f"Drifting {side} of lane centre"
        if name == "proximity":
            dist, ttc = d.get("nearest_distance_m"), d.get("ttc_s")
            if dist is None:
                return "Vehicle ahead is close"
            txt = f"{d.get('nearest_label', 'Vehicle')} {dist:.0f} m ahead"
            return txt + (f", collision in {ttc:.1f} s" if ttc else "")
        if name == "closing_speed":
            return f"Closing at {d.get('closing_mps', 0):.0f} m/s"
    except Exception:
        pass
    return ""


def explain_now(assessment: RiskAssessment, details: dict, min_points: float = 3.0, top_k: int = 4) -> list:
    """List of {feature, label, points, share, detail}, biggest contributor first."""
    total = sum(assessment.contributions.values()) + assessment.interaction_bonus
    items = []
    for name, pts in assessment.contributions.items():
        if pts >= min_points:
            items.append({
                "feature": name, "label": FEATURE_LABELS[name], "points": round(pts, 1),
                "share": round(pts / total, 3) if total > 0 else 0.0,
                "detail": _detail_text(name, details),
            })
    if assessment.interaction_bonus >= 1.0:
        items.append({
            "feature": "interaction", "label": "Impaired driver + road hazard",
            "points": round(assessment.interaction_bonus, 1),
            "share": round(assessment.interaction_bonus / total, 3) if total > 0 else 0.0,
            "detail": "Driver state and road conditions are dangerous together",
        })
    items.sort(key=lambda r: r["points"], reverse=True)
    return items[:top_k]


_TREND_TEXT = {
    "drowsiness": "Drowsiness is building",
    "distraction": "Attention is drifting off the road",
    "phone": "Phone use is starting",
    "lane": "Vehicle is drifting in the lane",
    "proximity": "Gap to the vehicle ahead is shrinking",
    "closing_speed": "Closing speed is increasing",
}


def explain_trend(window: np.ndarray | None, span: int = 6, min_rise: float = 0.12, top_k: int = 3) -> list:
    """Signals that rose over the last `span` samples (~3 s at 2 Hz)."""
    if window is None or len(window) < span:
        return []
    recent = window[-span:]
    rise = recent[-1] - recent[0]
    out = []
    for i in np.argsort(-rise):
        if rise[i] >= min_rise and recent[-1][i] >= 0.2:
            name = FEATURE_NAMES[i]
            out.append({"feature": name, "label": _TREND_TEXT[name], "rise": round(float(rise[i]), 2)})
        if len(out) >= top_k:
            break
    return out
