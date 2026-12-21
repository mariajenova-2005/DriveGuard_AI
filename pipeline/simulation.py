"""Scenario simulator: runs the whole stack without cameras or CV models.

Useful for demos, UI development and tests. It replays a 100 s driving story
(attentive -> distracted -> phone + drift -> vehicle approach -> drowsy -> combined
danger -> recovery) with noise, and renders simple synthetic camera views.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

CYCLE_S = 100.0


def _bump(t, start, end, peak, rise=2.0, fall=3.0):
    """Smooth pulse: ramps to `peak` over `rise`, holds, decays over `fall`."""
    if t < start or t > end + fall:
        return 0.0
    if t < start + rise:
        x = (t - start) / rise
    elif t <= end:
        x = 1.0
    else:
        x = 1.0 - (t - end) / fall
    return peak * (x * x * (3 - 2 * x))


class ScenarioSimulator:
    def __init__(self, seed: int = 7):
        self.rng = np.random.RandomState(seed)
        self.t0 = None

    def reset(self):
        self.t0 = None

    def raw(self, t: float) -> tuple[dict, dict]:
        if self.t0 is None:
            self.t0 = t
        s = (t - self.t0) % CYCLE_S
        n = lambda a=0.02: float(self.rng.randn() * a)
        distraction = _bump(s, 8, 18, 0.85) + _bump(s, 26, 36, 0.55) + _bump(s, 78, 88, 0.85)
        phone = _bump(s, 24, 36, 0.9, rise=3.0) + _bump(s, 79, 88, 0.85, rise=3.0)
        lane = _bump(s, 30, 40, 0.75, rise=4.0) + _bump(s, 68, 76, 0.55, rise=4.0) + _bump(s, 82, 90, 0.7, rise=3.0)
        drowsy = _bump(s, 56, 86, 0.95, rise=14.0, fall=6.0)
        prox = _bump(s, 42, 50, 0.9, rise=6.0, fall=3.0) + _bump(s, 80, 90, 0.95, rise=6.0, fall=3.0)
        closing = 0.85 * _bump(s, 40, 48, 0.9, rise=5.0, fall=2.0) + 0.9 * _bump(s, 78, 88, 0.9, rise=5.0, fall=2.0)
        raw = {
            "drowsiness": drowsy + 0.02 + abs(n()), "distraction": distraction + abs(n()),
            "phone": phone + abs(n(0.01)), "lane": lane + abs(n()), "proximity": prox + abs(n(0.03)),
            "closing_speed": closing + abs(n(0.02)),
        }
        raw = {k: float(min(1.0, v)) for k, v in raw.items()}
        d = raw
        details = {
            "ear": round(0.30 - 0.17 * d["drowsiness"], 3), "mar": round(0.25 + 0.5 * (d["drowsiness"] > 0.7), 2),
            "eye_closed_s": round(2.0 * max(0.0, d["drowsiness"] - 0.6), 2), "perclos": round(0.4 * d["drowsiness"], 3),
            "yawning": bool(d["drowsiness"] > 0.75), "yaw": round(38 * d["distraction"], 1),
            "pitch": round(-12 * d["phone"], 1), "off_road_s": round(3.5 * d["distraction"], 2), "face_present": True,
            "phone_conf": round(0.9 * (d["phone"] > 0.1), 2), "ego_moving": True,
            "lane_detected": True, "lane_offset": round(0.9 * d["lane"] * (1 if int(s / 20) % 2 else -1), 3),
            "nearest_distance_m": round(45 - 40 * d["proximity"], 1) if d["proximity"] > 0.15 else None,
            "ttc_s": round(max(1.0, 6.5 - 5 * d["proximity"]), 1) if d["closing_speed"] > 0.2 else None,
            "closing_mps": round(15 * d["closing_speed"], 1), "nearest_label": "Car", "traffic_controls": [],
        }
        return raw, details

    # ------------------------------------------------------------------ synthetic frames
    def road_frame(self, raw: dict, details: dict, w=640, h=360):
        img = np.zeros((h, w, 3), np.uint8)
        img[:] = (58, 46, 40)                                       # sky
        cv2.rectangle(img, (0, int(0.55 * h)), (w, h), (72, 70, 68), -1)   # asphalt
        off = details["lane_offset"] * 60
        hor = int(0.55 * h)
        cv2.line(img, (int(w * .12 - off), h), (int(w * .44), hor), (230, 230, 230), 4)
        cv2.line(img, (int(w * .88 - off), h), (int(w * .56), hor), (230, 230, 230), 4)
        for k in range(6):
            y0 = hor + int((h - hor) * (k / 6) ** 1.6)
            y1 = hor + int((h - hor) * ((k + .45) / 6) ** 1.6)
            cv2.line(img, (int(w / 2 - off * k / 6), y0), (int(w / 2 - off * (k + .45) / 6), y1), (0, 200, 240), 2)
        if details["nearest_distance_m"]:
            d = details["nearest_distance_m"]
            bh = int(np.clip(1800 / d, 12, 190))
            bw = int(bh * 1.3)
            cx, by = w // 2 - int(off * .3), hor + int(bh * .7)
            cv2.rectangle(img, (cx - bw // 2, by - bh), (cx + bw // 2, by), (50, 50, 190), -1)
            cv2.rectangle(img, (cx - bw // 2, by - bh), (cx + bw // 2, by), (0, 255, 255), 2)
            cv2.putText(img, f"car {d:.0f} m", (cx - bw // 2, by - bh - 6), cv2.FONT_HERSHEY_SIMPLEX, .5, (0, 255, 255), 1)
        cv2.putText(img, "SIMULATED ROAD VIEW", (10, 20), cv2.FONT_HERSHEY_SIMPLEX, .5, (200, 200, 200), 1)
        return img

    def driver_frame(self, raw: dict, details: dict, w=480, h=360):
        img = np.full((h, w, 3), (44, 38, 34), np.uint8)
        yaw = details["yaw"]
        cx, cy = int(w / 2 + yaw * 3), int(h / 2 + 20 * raw["phone"])
        cv2.ellipse(img, (cx, cy), (70, 90), 0, 0, 360, (150, 170, 200), -1)
        eye_h = max(1, int(9 * (1 - raw["drowsiness"])))
        for dx in (-28, 28):
            cv2.ellipse(img, (cx + dx + int(yaw * .3), cy - 20), (14, eye_h), 0, 0, 360, (30, 30, 30), -1)
        cv2.ellipse(img, (cx, cy + 45), (18, 4 + int(22 * (details["mar"] > .6))), 0, 0, 360, (40, 40, 110), -1)
        if raw["phone"] > 0.3:
            cv2.rectangle(img, (cx + 60, cy - 10), (cx + 95, cy + 60), (25, 25, 25), -1)
            cv2.rectangle(img, (cx + 60, cy - 10), (cx + 95, cy + 60), (0, 200, 255), 2)
            cv2.putText(img, "phone", (cx + 52, cy - 16), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 200, 255), 1)
        cv2.putText(img, "SIMULATED DRIVER VIEW", (10, 20), cv2.FONT_HERSHEY_SIMPLEX, .5, (200, 200, 200), 1)
        return img
