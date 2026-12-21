"""Hand-gesture interaction: MediaPipe HandLandmarker -> rule-based classifier -> action state machine.

`classify` is a pure function on 21 hand landmarks (unit-testable without a camera).
"""
from __future__ import annotations

import math
import urllib.request
from collections import deque
from pathlib import Path

import numpy as np

HAND_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
                  "hand_landmarker/float16/1/hand_landmarker.task")

GESTURE_INFO = {
    "thumbs_up":   ("👍", "Thumbs up",   "Warning acknowledged"),
    "open_palm":   ("✋", "Open palm",   "Alerts silenced"),
    "wave":        ("👋", "Wave",        "Emergency mode"),
    "one_finger":  ("☝️", "One finger",  "More dashboard info"),
    "two_fingers": ("✌️", "Two fingers", "Cancel / confirm"),
    "pinch":       ("🤏", "Pinch",       "Toggle voice"),
}
CONNECTIONS = [(0,1),(1,2),(2,3),(3,4),(0,5),(5,6),(6,7),(7,8),(5,9),(9,10),(10,11),(11,12),
               (9,13),(13,14),(14,15),(15,16),(13,17),(17,18),(18,19),(19,20),(0,17)]


def _d(a, b) -> float:
    return float(math.hypot(a[0] - b[0], a[1] - b[1]))


def finger_states(lm):
    """lm: (21, 2+) landmarks in square-pixel units. Returns ({finger: extended}, hand_size)."""
    size = max(1e-6, _d(lm[0], lm[9]))
    ext = {}
    for name, (mcp, tip) in {"index": (5, 8), "middle": (9, 12), "ring": (13, 16), "pinky": (17, 20)}.items():
        ext[name] = _d(lm[tip], lm[0]) > 1.4 * _d(lm[mcp], lm[0])
    ext["thumb"] = _d(lm[4], lm[5]) > 0.85 * size and _d(lm[4], lm[17]) > _d(lm[3], lm[17])
    return ext, size


def classify(lm) -> str | None:
    lm = np.asarray(lm, dtype=float)
    e, size = finger_states(lm)
    four = [e["index"], e["middle"], e["ring"], e["pinky"]]
    if _d(lm[4], lm[8]) < 0.25 * size and (e["middle"] or e["ring"] or e["pinky"]):
        return "pinch"
    if e["thumb"] and not any(four) and lm[4][1] < lm[5][1] - 0.3 * size and lm[4][1] < lm[0][1] - 0.5 * size:
        return "thumbs_up"
    if all(four):
        return "open_palm"
    if e["index"] and e["middle"] and not e["ring"] and not e["pinky"]:
        return "two_fingers"
    if e["index"] and not e["middle"] and not e["ring"] and not e["pinky"]:
        return "one_finger"
    return None


def ensure_hand_model(path: str) -> str:
    p = Path(path)
    if p.exists() and p.stat().st_size < 1_000_000:          # partial / failed earlier download
        p.unlink()
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        print(f"[gesture] downloading MediaPipe hand model to {p} ...")
        err = None
        for url in (HAND_MODEL_URL, HAND_MODEL_URL.replace("/1/", "/latest/")):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=60) as r, open(p, "wb") as f:
                    f.write(r.read())
                break
            except Exception as exc:
                err = exc
        if not p.exists() or p.stat().st_size < 1_000_000:
            raise RuntimeError(f"download failed ({err}). Open {HAND_MODEL_URL} in a browser and save it as {p}")
    return str(p)


class HandTracker:
    def __init__(self, model_path: str):
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        self._mp = mp
        opts = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=ensure_hand_model(model_path)),
            running_mode=vision.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.35, min_hand_presence_confidence=0.35, min_tracking_confidence=0.35)
        self._lm = vision.HandLandmarker.create_from_options(opts)
        self._last_ms = -1

    def process(self, frame_bgr, t: float):
        """-> 21x2 normalised landmarks or None"""
        import cv2
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        ts = max(int(t * 1000), self._last_ms + 1)
        self._last_ms = ts
        res = self._lm.detect_for_video(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb), ts)
        if not res.hand_landmarks:
            return None
        return np.array([[p.x, p.y] for p in res.hand_landmarks[0]], dtype=float)


class GestureController:
    """Turns per-frame gestures into debounced events and persistent UI state."""
    HOLD_S = 0.3
    COOLDOWN_S = 1.5
    SILENCE_S = 30.0
    ACK_S = 10.0

    def __init__(self):
        self.tracking_ok, self.tracking_msg = False, "starting"
        self.reset()

    def set_status(self, ok: bool, msg: str = ""):
        self.tracking_ok, self.tracking_msg = ok, msg

    def reset(self):
        self.silenced_until = self.ack_until = self._cool = 0.0
        self.emergency = self.detail = self.voice_muted = False
        self.event = None
        self._id = 0
        self._cur = None
        self._since = 0.0
        self._fired = False
        self._xs: deque = deque()
        self.current = None
        self.progress = 0.0
        self._votes: deque = deque(maxlen=6)
        self.hand, self.fingers = False, []

    def update(self, t: float, lm, aspect: float = 1.0) -> None:
        raw = None
        self.hand = lm is not None
        if lm is not None:
            lm = np.asarray(lm, dtype=float) * (aspect, 1.0)       # square pixels so distances are true
            raw = classify(lm)
            e, _ = finger_states(lm)
            self.fingers = [bool(e[k]) for k in ("thumb", "index", "middle", "ring", "pinky")]
            self._xs.append((t, float(lm[0][0])))
        else:
            self.fingers = []
        self._votes.append(raw)                                     # majority vote removes flicker
        top, n = max(((v, self._votes.count(v)) for v in set(self._votes)), key=lambda x: x[1])
        g = top if n >= min(4, len(self._votes)) else None
        self.current = g
        while self._xs and t - self._xs[0][0] > 1.4:
            self._xs.popleft()
        if lm is None:
            self._xs.clear()
        if g == "open_palm" and self._is_wave():
            self._xs.clear(); self._cur = None
            return self._fire("wave", t)
        if g != self._cur:
            self._cur, self._since, self._fired = g, t, False
        self.progress = 0.0 if g is None or self._fired else min(1.0, (t - self._since) / self.HOLD_S)
        if g and not self._fired and t - self._since >= self.HOLD_S:
            if g == "open_palm" and self._x_range(0.6, t) > 0.07:      # moving hand: might be a wave
                return
            self._fired = True
            self._fire(g, t)

    def _x_range(self, window: float, t: float) -> float:
        xs = [x for (ts, x) in self._xs if t - ts <= window]
        return (max(xs) - min(xs)) if xs else 0.0

    def _is_wave(self) -> bool:
        xs = [x for _, x in self._xs]
        if len(xs) < 8 or max(xs) - min(xs) < 0.08:
            return False
        rev, last_dir, anchor = 0, 0, xs[0]
        for x in xs[1:]:
            if abs(x - anchor) < 0.035:
                continue
            d = 1 if x > anchor else -1
            if last_dir and d != last_dir:
                rev += 1
            last_dir, anchor = d, x
        return rev >= 2

    def inject(self, name: str, t: float) -> bool:
        if name not in GESTURE_INFO:
            return False
        self._cool = 0.0
        self._fire(name, t, source="manual")
        return True

    def _fire(self, name: str, t: float, source: str = "camera"):
        if t < self._cool:
            return
        self._cool = t + self.COOLDOWN_S
        action = ""
        if name == "thumbs_up":
            self.ack_until = t + self.ACK_S; action = "Warning acknowledged"
        elif name == "open_palm":
            self.silenced_until = t + self.SILENCE_S; action = f"Alerts silenced for {int(self.SILENCE_S)} seconds"
        elif name == "wave":
            self.emergency = True; self.silenced_until = 0.0; action = "Emergency mode activated"
        elif name == "one_finger":
            self.detail = not self.detail; action = "Detailed view " + ("on" if self.detail else "off")
        elif name == "two_fingers":
            if self.emergency:
                self.emergency = False; action = "Emergency cancelled"
            else:
                action = "Confirmed"
        elif name == "pinch":
            self.voice_muted = not self.voice_muted; action = "Voice " + ("muted" if self.voice_muted else "on")
        self._id += 1
        icon, label, _ = GESTURE_INFO[name]
        self.event = {"id": self._id, "name": name, "icon": icon, "label": label, "action": action, "source": source}

    def state(self, t: float) -> dict:
        return {"current": self.current, "progress": round(self.progress, 2), "event": self.event,
                "silenced": t < self.silenced_until, "silence_left": max(0, round(self.silenced_until - t)),
                "acknowledged": t < self.ack_until, "emergency": self.emergency,
                "detail": self.detail, "voice_muted": self.voice_muted,
                "tracking": {"ok": self.tracking_ok, "msg": self.tracking_msg, "hand": self.hand},
                "fingers": self.fingers}
