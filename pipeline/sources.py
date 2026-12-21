"""Threaded frame sources (webcam index, video file or RTSP/HTTP stream).

Webcams are opened defensively: on Windows the DirectShow backend is tried first (the default
Media Foundation backend is the usual reason a laptop camera 'does not open'), the camera is asked
for 640x480, and a few frames are read to make sure real images arrive.
"""
from __future__ import annotations

import sys
import threading
import time

import cv2


def open_camera(index: int, warmup_frames: int = 40):
    """-> (cap, backend_name). Raises RuntimeError with a human-readable fix list."""
    backends = [("DSHOW", getattr(cv2, "CAP_DSHOW", 700)), ("MSMF", getattr(cv2, "CAP_MSMF", 1400)),
                ("ANY", cv2.CAP_ANY)] if sys.platform.startswith("win") else [("ANY", cv2.CAP_ANY)]
    tried = []
    for name, be in backends:
        cap = cv2.VideoCapture(index, be)
        if not cap.isOpened():
            tried.append(f"{name}: not opened"); cap.release(); continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok = False
        for _ in range(warmup_frames):               # cameras often return black/empty frames for the first second
            ok, frame = cap.read()
            if ok and frame is not None and frame.size and frame.mean() > 2:
                return cap, name
            time.sleep(0.03)
        tried.append(f"{name}: opened but no usable frames")
        cap.release()
    raise RuntimeError(
        f"Cannot open camera {index} ({'; '.join(tried)}). Fixes: 1) close Zoom/Teams/Skype/Windows Camera and other browser tabs "
        "using the webcam; 2) Windows Settings > Privacy & security > Camera > turn ON 'Let desktop apps access your camera'; "
        f"3) try camera index {index + 1}; 4) or use the 'Browser webcam' source, which asks the browser for permission.")


class FrameSource:
    def __init__(self, spec: str, loop_files: bool = True):
        self.spec = str(spec).strip()
        self.is_file = not (self.spec.isdigit() or "://" in self.spec)
        self.loop_files = loop_files
        self.backend = "file"
        if self.spec.isdigit():
            self.cap, self.backend = open_camera(int(self.spec))
        else:
            self.cap = cv2.VideoCapture(self.spec)
            if not self.cap.isOpened():
                raise RuntimeError(f"Cannot open video source '{spec}'")
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        if not self.is_file and self.fps > 60:
            self.fps = 30.0
        self._frame = None
        self._lock = threading.Lock()
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        period = 1.0 / self.fps if self.is_file else 0.0
        while not self._stop:
            t0 = time.time()
            ok, frame = self.cap.read()
            if not ok:
                if self.is_file and self.loop_files:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                time.sleep(0.05)
                continue
            with self._lock:
                self._frame = frame
            if period:
                time.sleep(max(0.0, period - (time.time() - t0)))

    def read(self):
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def release(self):
        self._stop = True
        self._thread.join(timeout=1.0)
        self.cap.release()
