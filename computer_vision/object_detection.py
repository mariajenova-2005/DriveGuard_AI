"""YOLO wrapper (Ultralytics) + a small IoU tracker.

COCO class ids used: person 0, bicycle 1, car 2, motorcycle 3, bus 5, truck 7,
traffic light 9, stop sign 11, cell phone 67.
Swap `models/yolo/best.pt` in for a fine-tuned model (see README, 'Fine-tuning').
"""
from __future__ import annotations

from collections import deque

from pipeline.signals import Detection

ROAD_CLASSES = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck",
                9: "traffic light", 11: "stop sign"}
PHONE_CLASS = {67: "cell phone"}


class ObjectDetector:
    def __init__(self, weights: str = "yolov8n.pt", conf: float = 0.35, imgsz: int = 640):
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError("Install Ultralytics: pip install ultralytics") from exc
        from config import MODELS_DIR
        custom = MODELS_DIR / "yolo" / "best.pt"
        self.model = YOLO(str(custom) if custom.exists() else weights)
        self.conf = conf
        self.imgsz = imgsz

    def detect(self, frame, classes: dict) -> list[Detection]:
        res = self.model.predict(frame, classes=list(classes), conf=self.conf, imgsz=self.imgsz,
                                 verbose=False)[0]
        out = []
        for b in res.boxes:
            cid = int(b.cls[0])
            out.append(Detection(classes.get(cid, str(cid)), float(b.conf[0]),
                                 tuple(float(v) for v in b.xyxy[0].tolist())))
        return out


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


class SimpleTracker:
    """Greedy IoU tracker; enough for per-vehicle distance histories."""

    def __init__(self, iou_thr: float = 0.25, max_age_s: float = 1.0):
        self.iou_thr = iou_thr
        self.max_age_s = max_age_s
        self._next = 1
        self.tracks: dict[int, dict] = {}

    def update(self, dets: list[Detection], t: float) -> list[Detection]:
        unmatched = list(range(len(dets)))
        for tid, tr in sorted(self.tracks.items()):
            best, best_iou = None, self.iou_thr
            for i in unmatched:
                if dets[i].label != tr["label"]:
                    continue
                v = iou(tr["box"], dets[i].xyxy)
                if v > best_iou:
                    best, best_iou = i, v
            if best is not None:
                dets[best].track_id = tid
                tr.update(box=dets[best].xyxy, t=t)
                unmatched.remove(best)
        for i in unmatched:
            tid = self._next
            self._next += 1
            dets[i].track_id = tid
            self.tracks[tid] = {"box": dets[i].xyxy, "t": t, "label": dets[i].label,
                                "hist": deque(maxlen=40)}
        for tid in [k for k, v in self.tracks.items() if t - v["t"] > self.max_age_s]:
            del self.tracks[tid]
        return dets
