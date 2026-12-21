"""Phone-usage estimation from YOLO 'cell phone' detections in the driver camera."""
from __future__ import annotations

from pipeline.signals import Detection, clip01


class PhoneUsageEstimator:
    def __init__(self, hold_gap_s: float = 0.6, full_score_s: float = 2.0, min_conf: float = 0.3):
        self.hold_gap_s = hold_gap_s
        self.full_score_s = full_score_s
        self.min_conf = min_conf
        self.reset()

    def reset(self):
        self._since = None
        self._last_seen = None
        self._conf = 0.0
        self._near = 0.6

    def update(self, t: float, phones: list[Detection], face_bbox, ego_moving: bool) -> tuple[float, dict]:
        best = max((p for p in phones if p.conf >= self.min_conf), key=lambda p: p.conf, default=None)
        if best is not None:
            self._last_seen = t
            self._since = self._since if self._since is not None else t
            self._conf = 0.7 * self._conf + 0.3 * best.conf
            self._near = 1.0 if face_bbox is not None and self._near_face(best, face_bbox) else 0.65
        elif self._last_seen is not None and t - self._last_seen > self.hold_gap_s:
            self._since = None
            self._conf *= 0.5
        held = 0.0 if self._since is None else t - self._since
        active = self._since is not None
        base = clip01(0.35 * self._conf / 0.6 + 0.65 * held / self.full_score_s) if active else 0.0
        score = clip01(base * self._near * (1.0 if ego_moving else 0.4))
        return score, {"phone_conf": round(self._conf if active else 0.0, 2), "phone_held_s": round(held, 2),
                       "phone_near_face": bool(self._near >= 1.0 and active), "ego_moving": bool(ego_moving)}

    @staticmethod
    def _near_face(phone: Detection, face_bbox) -> bool:
        fx1, fy1, fx2, fy2 = face_bbox
        w, h = fx2 - fx1, fy2 - fy1
        ex1, ey1, ex2, ey2 = fx1 - 0.8 * w, fy1 - 0.4 * h, fx2 + 0.8 * w, fy2 + 0.9 * h
        cx, cy = phone.center
        return ex1 <= cx <= ex2 and ey1 <= cy <= ey2
