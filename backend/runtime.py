"""Runs the pipeline in a background thread and exposes its latest state."""
from __future__ import annotations

import threading
import time

import cv2

from backend.database import crud
from backend.websocket.manager import manager
from config import Settings
from pipeline.engine import DriveGuardEngine
from pipeline.sources import FrameSource


class PipelineRuntime:
    def __init__(self, settings: Settings):
        self.s = settings
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.session_id: int | None = None
        self.mode: str | None = None
        self.driver = ""
        self.latest: dict | None = None
        self.jpeg = {"driver": None, "road": None}
        self.error: str | None = None
        self.started_at: float | None = None
        self.engine = None
        self._obs = None            # latest measurement from the browser face tracker: (time, dict)

    # ------------------------------------------------------------------ lifecycle
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, mode: str, driver: str = "Driver", driver_source: str | None = None,
              road_source: str | None = None) -> dict:
        if self.running:
            raise RuntimeError("A session is already running")
        if mode not in ("simulate", "camera", "browser"):
            raise ValueError("mode must be 'simulate', 'camera' or 'browser'")
        self._obs = None
        self.error = None
        engine = self.engine = DriveGuardEngine(self.s, mode)          # may raise (missing models etc.) -> caller reports it
        sources = {}
        if mode == "camera":
            ds = driver_source if driver_source is not None else self.s.driver_source
            rs = road_source if road_source is not None else self.s.road_source
            try:
                if ds != "":
                    sources["driver"] = FrameSource(ds)
                if rs != "":
                    sources["road"] = FrameSource(rs)
            except Exception:
                for src in sources.values():
                    src.release()
                raise
            if not sources:
                raise ValueError("Camera mode needs a driver and/or road video source")
        self.session_id = crud.create_session(driver, mode)
        self.mode, self.driver = mode, driver
        self.latest = None
        self.started_at = time.time()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, args=(engine, sources), daemon=True)
        self._thread.start()
        return self.status()

    def ingest(self, obs: dict):
        with self._lock:
            self._obs = (time.time(), obs)

    def _browser_obs(self):
        with self._lock:
            o = self._obs
        if o is None:
            return None
        return o[1] if time.time() - o[0] < 1.5 else {"present": False}      # browser stopped sending = no face

    def stop(self) -> dict:
        if self.running:
            self._stop.set()
            self._thread.join(timeout=5)
        return self.status()

    def status(self) -> dict:
        return {"running": self.running, "session_id": self.session_id, "mode": self.mode, "driver": self.driver,
                "error": self.error, "uptime_s": round(time.time() - self.started_at, 1) if self.running else 0}

    # ------------------------------------------------------------------ loop
    def _encode(self, img):
        if img is None:
            return None
        w = self.s.vision.max_stream_width
        if img.shape[1] > w:
            img = cv2.resize(img, (w, int(img.shape[0] * w / img.shape[1])))
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 72])
        return buf.tobytes() if ok else None

    def _loop(self, engine: DriveGuardEngine, sources: dict):
        period = 1.0 / self.s.target_fps
        last_log = last_pub = 0.0
        last_alert_id = 0
        sid = self.session_id
        try:
            while not self._stop.is_set():
                t0 = time.time()
                if engine.mode == "browser":
                    obs = self._browser_obs()
                    if obs is None:
                        time.sleep(0.05)
                        continue
                    out = engine.step_browser(t0, obs)
                    df = rf = None
                else:
                    df = sources["driver"].read() if "driver" in sources else None
                    rf = sources["road"].read() if "road" in sources else None
                    if engine.mode == "camera" and df is None and rf is None:
                        time.sleep(0.02)
                        continue
                    out = engine.step(t0, df, rf)
                tel = out.telemetry
                tel["session_id"] = sid
                with self._lock:
                    self.latest = tel
                    self.jpeg["driver"] = self._encode(out.driver_frame)
                    self.jpeg["road"] = self._encode(out.road_frame)
                if t0 - last_pub >= 0.1:
                    last_pub = t0
                    manager.publish_threadsafe(tel)
                if t0 - last_log >= 1.0 / self.s.log_hz:
                    last_log = t0
                    crud.log_telemetry(sid, tel)
                a = tel["alert"]
                if a["fired"] and a["id"] != last_alert_id:
                    last_alert_id = a["id"]
                    crud.log_alert(sid, a)
                time.sleep(max(0.0, period - (time.time() - t0)))
        except Exception as exc:                                  # surface pipeline crashes to the UI
            self.error = f"{type(exc).__name__}: {exc}"
            print("[runtime] pipeline crashed:", self.error)
        finally:
            for src in sources.values():
                src.release()
            crud.end_session(sid)
            manager.publish_threadsafe({"event": "stopped", "session_id": sid, "error": self.error})

    def frame(self, which: str):
        with self._lock:
            return self.jpeg.get(which)
