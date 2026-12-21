"""Draws the face landmarks and drowsiness read-outs on a driver frame (what you see in the dashboard / try_face.py)."""
from __future__ import annotations

import cv2
import numpy as np

from computer_vision.drowsiness import LEFT_EYE, MOUTH_H, MOUTH_V, RIGHT_EYE

LIPS = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95, 78]
OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150,
        136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]


def draw_face(img, obs, det: dict | None = None):
    det = det or {}
    h, w = img.shape[:2]
    if obs is None or not obs.present or obs.landmarks_px is None:
        cv2.rectangle(img, (0, 0), (w, 30), (40, 40, 200), -1)
        cv2.putText(img, "NO FACE FOUND - face the camera, add light", (8, 21), cv2.FONT_HERSHEY_SIMPLEX, .58, (255, 255, 255), 2)
        return img
    lm = obs.landmarks_px
    closed = det.get("eye_closed_s", 0) > 0.15 or (det.get("ear") is not None and det.get("ear_threshold") is not None and det["ear"] < det["ear_threshold"])
    eye_col = (60, 60, 255) if closed else (80, 255, 120)
    for p in lm:                                                   # every one of the 478 landmark points
        cv2.circle(img, (int(p[0]), int(p[1])), 1, (255, 190, 90), -1)
    cv2.polylines(img, [np.array([lm[i] for i in OVAL], np.int32)], True, (200, 140, 255), 1, cv2.LINE_AA)
    for eye in (RIGHT_EYE, LEFT_EYE):
        pts = np.array([lm[i] for i in eye], np.int32)
        cv2.polylines(img, [pts], True, eye_col, 2, cv2.LINE_AA)
        for p in pts:
            cv2.circle(img, tuple(int(v) for v in p), 3, eye_col, -1)
    mar = det.get("mar") or 0
    mcol = (60, 200, 255) if det.get("yawning") or mar > 0.6 else (255, 160, 255)
    cv2.polylines(img, [np.array([lm[i] for i in LIPS], np.int32)], True, mcol, 1, cv2.LINE_AA)
    # read-out panel
    ear, thr = det.get("ear"), det.get("ear_threshold")
    status = "EYES CLOSED" if closed else "eyes open"
    if det.get("calibrating"):
        status = "calibrating - look straight, eyes open"
    rows = [f"EAR {ear if ear is not None else '-'}  (closed < {thr})", f"closed {det.get('eye_closed_s', 0):.1f}s  PERCLOS {100 * det.get('perclos', 0):.0f}%",
            f"MAR {mar:.2f}  yawns {det.get('yawns_60s', 0)}  blinks/min {det.get('blinks_per_min', 0)}", status]
    cv2.rectangle(img, (0, 0), (min(w, 330), 18 * len(rows) + 8), (20, 10, 30), -1)
    for i, r in enumerate(rows):
        cv2.putText(img, r, (6, 18 + 18 * i), cv2.FONT_HERSHEY_SIMPLEX, .5, (60, 60, 255) if (i == 3 and closed) else (240, 230, 255), 1, cv2.LINE_AA)
    return img
